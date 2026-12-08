from subway_findings import get_subway_findings
from forecast_lookup import get_pickup_forecast, get_neighborhood_forecast
from incident_lookup import get_subway_incident

def dispatch_tool(tool_name: str, **arguments) -> dict:
    if tool_name == "get_subway_findings":
        return get_subway_findings(**arguments)

    if tool_name == "get_pickup_forecast":
        return get_pickup_forecast(**arguments)

    if tool_name == "get_neighborhood_forecast":
        return get_neighborhood_forecast(**arguments)

    if tool_name == "get_subway_incident":
        return get_subway_incident(**arguments)

    raise ValueError(f"Unknown tool: {tool_name}")

if __name__ == '__main__':
    print(dispatch_tool('get_subway_findings'))
