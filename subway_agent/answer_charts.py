"""Turn tool results into chart data without asking the model to supply numbers."""


def chart_for(tool_name: str, data: dict) -> dict | None:
    if "error" in data:
        return None

    if tool_name == "get_neighborhood_forecast":
        rows = [
            {"label": "Forecast", "value": data["predicted_completed_pickups"], "tone": "forecast"},
        ]
        if data["actual_completed_pickups"] is not None:
            rows.append({"label": "Actual", "value": data["actual_completed_pickups"], "tone": "actual"})
        return {
            "title": f"{data['neighborhood']} · forecast vs. actual",
            "unit": "Completed pickups in the target hour",
            "rows": rows,
        }

    if tool_name == "get_subway_findings":
        results = {"Study-wide": data, **data.get("by_borough", {})}
        return {
            "title": "Estimated pickup changes during subway disruptions",
            "unit": "Additional completed pickups per hour",
            "rows": [
                {
                    "label": label,
                    "value": result["estimated_additional_pickups_per_hour"],
                    "interval": result["confidence_interval_95"],
                }
                for label, result in results.items()
            ],
            "note": "Lines show 95% confidence intervals. Borough estimates come from the borough-varying model.",
        }

    if tool_name == "get_subway_incident":
        return {
            "title": "Estimated pickup changes by taxi zone",
            "unit": "Additional completed pickups per hour",
            "rows": [
                {
                    "label": f"Incident {row['event_id']} · zone {row['taxi_zone_id']}",
                    "value": row["adjusted_pickup_contrast_per_hour"],
                }
                for row in data["results_by_episode_and_taxi_zone"][:24]
            ],
            "note": "These are matched comparisons for individual zones. The study-wide interval does not apply.",
        }

    return None
