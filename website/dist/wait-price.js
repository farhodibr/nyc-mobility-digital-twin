(function(root){
  'use strict';
  // Wait and fare forecasts for the selected zone. Each zone file loads only when the zone is chosen.
  const METRICS=[
    {key:'wait',label:'Median wait',short:'wait',format:v=>v.toFixed(1)+' min',better:'lower'},
    {key:'fareMile',label:'Base fare per mile',short:'fare per mile',format:v=>'$'+v.toFixed(2),better:'lower'},
    {key:'fareMinute',label:'Base fare per minute',short:'fare per minute',format:v=>'$'+v.toFixed(2),better:'lower'}
  ];
  const core={
    METRICS,
    // Same publication rule as pickups: an outcome is shown two hours after its hour ends.
    isRevealed(horizon,elapsed){return elapsed>=horizon+3;},
    forecast(zoneData,metric,origin,horizon){const v=zoneData.forecast[metric][origin*6+horizon-1];return v===null||v===undefined?null:v;},
    actual(zoneData,metric,hour){const i=hour-zoneData.actualStartHour;if(i<0||i>=zoneData.actual[metric].length)return null;const v=zoneData.actual[metric][i];return v===null||v===undefined?null:v;},
    sixHours(zoneData,origin,originHour,elapsed){
      return Array.from({length:6},(_,i)=>{
        const horizon=i+1,target=originHour+horizon,revealed=this.isRevealed(horizon,elapsed),row={horizon,target};
        for(const m of METRICS){row[m.key]=this.forecast(zoneData,m.key,origin,horizon);row[m.key+'Actual']=revealed?this.actual(zoneData,m.key,target):null;}
        return row;
      });
    },
    bestHour(rows,metric){
      let best=null;
      for(const row of rows)if(row[metric]!==null&&(best===null||row[metric]<best[metric]))best=row;
      return best;
    },
    validateZone(zoneData,originCount){
      for(const m of METRICS){
        const f=zoneData.forecast&&zoneData.forecast[m.key],a=zoneData.actual&&zoneData.actual[m.key];
        if(!Array.isArray(f)||f.length!==originCount*6)throw Error('Unexpected '+m.label+' forecast length.');
        if(!Array.isArray(a))throw Error('Missing '+m.label+' actuals.');
        if(!f.every(v=>v===null||(Number.isFinite(v)&&v>=0))||!a.every(v=>v===null||(Number.isFinite(v)&&v>=0)))throw Error('Invalid '+m.label+' values.');
      }
      return zoneData;
    }
  };
  if(typeof module==='object'&&module.exports){module.exports=core;return;}

  const $=id=>document.getElementById(id),cache=new Map();
  let summary=null,latest=null;
  const dataset=document.body.dataset.replay==='september'?'september-wait-price':'wait-price';
  function load(zone){
    if(!cache.has(zone))cache.set(zone,fetch(`${dataset}/zone-${zone}.json`).then(r=>{if(!r.ok)throw Error('zone file returned '+r.status);return r.json();}).catch(error=>{cache.delete(zone);throw error;}));
    return cache.get(zone);
  }
  fetch(dataset+'/summary.json').then(r=>r.ok?r.json():null).then(s=>{summary=s;if(latest)root.WaitPrice.render(latest);}).catch(()=>{});
  function cell(row,metric,elapsed){
    const td=document.createElement('td'),value=row[metric.key],actual=row[metric.key+'Actual'];
    const main=document.createElement('span');main.textContent=value===null?'—':metric.format(value);td.append(main);
    const sub=document.createElement('span');sub.className=actual===null?'wp-hidden':'wp-actual';
    if(actual===null){
      sub.textContent=core.isRevealed(row.horizon,elapsed)?'Unavailable':'Pending';
    }else{
      const label=document.createElement('span');label.className='wp-actual-label';label.textContent='Actual';
      const number=document.createElement('span');number.className='wp-actual-value';number.textContent=metric.format(actual);
      sub.append(label,number);
    }
    td.append(sub);
    return td;
  }
  function chart(svg,rows,metric,shortTime){
    const width=svg.clientWidth||320, height=200, left=58, right=width-24, bottom=164;
    const keys=[metric.key,metric.key+'Actual'];
    const values=rows.flatMap(row=>keys.map(key=>row[key])).filter(value=>value!==null);
    const top=Math.max(1,...values)*1.15;
    const x=i=>left+i*(right-left)/5, y=value=>bottom-value/top*146;
    svg.replaceChildren();
    svg.setAttribute('viewBox',`0 0 ${width} ${height}`);
    svg.setAttribute('aria-label',`${metric.label} by target hour. Forecast and available actual values are listed in the table below.`);
    function add(tag,attributes,label){
      const element=document.createElementNS('http://www.w3.org/2000/svg',tag);
      for(const [name,value] of Object.entries(attributes))element.setAttribute(name,value);
      if(label!==undefined)element.textContent=label;
      svg.append(element);
      return element;
    }
    for(let i=0;i<=3;i++){
      const value=top*i/3, position=y(value);
      add('line',{x1:left,x2:right,y1:position,y2:position,class:'chart-grid'});
      add('text',{x:left-8,y:position+4,'text-anchor':'end',class:'chart-tick'},metric.format(value));
    }
    rows.forEach((row,i)=>add('text',{x:x(i),y:188,'text-anchor':'middle',class:'chart-tick'},shortTime(row.target)));
    for(const [key,style,color] of [[keys[0],'chart-model','#265c91'],[keys[1],'chart-actual','#a5461a']]){
      rows.forEach((row,i)=>{
        const value=row[key], previous=rows[i-1]?.[key];
        if(value===null)return;
        if(previous!=null)add('line',{x1:x(i-1),x2:x(i),y1:y(previous),y2:y(value),class:style});
        add('circle',{cx:x(i),cy:y(value),r:4,fill:color});
      });
    }
  }
  let chartView;
  function drawCharts(){
    if(!chartView)return;
    for(const metric of METRICS)chart($('wp-chart-'+metric.key),chartView.rows,metric,chartView.shortTime);
  }
  const chartResize=new ResizeObserver(drawCharts);
  $('wp-metric').addEventListener('change', event => {
    $('wp-chart-view').dataset.metric = event.target.value;
    drawCharts();
  });
  for(const metric of METRICS)chartResize.observe($('wp-chart-'+metric.key));
  function draw(zoneData,ctx){
    const rows=core.sixHours(zoneData,ctx.origin,ctx.originHour,ctx.elapsed);
    chartView={rows,shortTime:ctx.shortTime};
    drawCharts();
    $('wp-zone').textContent=ctx.zoneName;
    const body=$('wp-table');body.replaceChildren();
    for(const row of rows){
      const tr=document.createElement('tr'),hour=document.createElement('td');hour.className='hour-label';hour.textContent=ctx.shortTime(row.target);
      const label=document.createElement('small');label.textContent=`+${row.horizon}h`;hour.append(label);tr.append(hour);
      for(const metric of METRICS)tr.append(cell(row,metric,ctx.elapsed));body.append(tr);
    }
    const shortest=core.bestHour(rows,'wait'),cheapest=core.bestHour(rows,'fareMile');
    $('wp-best-wait').textContent=shortest?`${ctx.shortTime(shortest.target)} · ${METRICS[0].format(shortest.wait)}`:'Not enough trips';
    $('wp-best-fare').textContent=cheapest?`${ctx.shortTime(cheapest.target)} · ${METRICS[1].format(cheapest.fareMile)}`:'Not enough trips';
    const missing=rows.filter(r=>r.wait===null||r.fareMile===null).length;
    $('wp-note').textContent=(missing?`${missing} of 6 hours have too few recent trips in this zone for a forecast. `:'')+
      (summary?`${summary.period||'April–June 2026'} trip-weighted MAE · ${summary.wait.model.toFixed(2)} min wait · $${summary.fareMile.model.toFixed(2)}/mile · $${summary.fareMinute.model.toFixed(2)}/min`:'');
    $('wp-status').textContent='';
  }
  root.WaitPrice={
    render(ctx){
      if(latest?.zone!==ctx.zone){
        chartView=null;
        for(const metric of METRICS)$('wp-chart-'+metric.key).replaceChildren();
        $('wp-table').replaceChildren();
        $('wp-zone').textContent=ctx.zoneName;
        $('wp-best-wait').textContent='—';
        $('wp-best-fare').textContent='—';
        $('wp-note').textContent='';
        $('wp-status').textContent='Loading wait and fare forecasts…';
      }
      latest=ctx;
      load(ctx.zone).then(zoneData=>{if(latest===ctx)draw(core.validateZone(zoneData,ctx.originCount),ctx);})
        .catch(error=>{if(latest===ctx){$('wp-table').replaceChildren();$('wp-status').textContent='Wait and fare forecasts could not load for this zone. '+error.message;}});
    }
  };
})(typeof window!=='undefined'?window:globalThis);
