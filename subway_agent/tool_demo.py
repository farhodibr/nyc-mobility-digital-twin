from dispatcher import dispatch_tool

tool_description = {
    'name': 'get_subway_findings',
    'description': (
        "Read the saved main result from the NYC subway disruption study, "
        "including the pickup estimate, confidence interval, and incident count."
    ),
    'parameters': {
        'type': 'object',
        'properties': {},
        'additionalProperties': False,
    },
}

if __name__ == "__main__":
    mock_tool_call = {"name": "get_subway_findings"}
    print(dispatch_tool(mock_tool_call["name"]))
