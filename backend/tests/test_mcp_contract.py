from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.mcp_contract import catalog, call_read_tool

READ=frozenset({"autonomous.read"})
W,C,P=map(str,[uuid4(),uuid4(),uuid4()])

def test_catalog_contains_only_fixed_read_tools():
    tools=catalog()
    assert len(tools)==10
    assert len({t["name"] for t in tools})==10
    assert all(t["annotations"]["readOnlyHint"] for t in tools)
    assert all(t["inputSchema"]["additionalProperties"] is False for t in tools)

def test_fixed_routes_and_query():
    calls=[]
    def get(path,query):
        calls.append((path,query))
        return {"synthetic":True}
    assert call_read_tool("list_projects",{"workspace_id":W,"company_id":C},scopes=READ,get_api=get)=={"synthetic":True}
    assert calls==[("/v1/workspaces/"+W+"/projects",{"company_id":C,"include_archived":False})]
    call_read_tool("list_my_tasks",{"workspace_id":W,"limit":25,"offset":50},scopes=READ,get_api=get)
    assert calls[-1]==("/v1/workspaces/"+W+"/my-tasks",{"limit":25,"offset":50})

@pytest.mark.parametrize("name,args",[
    ("list_projects",{"workspace_id":"../../admin","company_id":C}),
    ("list_projects",{"workspace_id":W,"company_id":C,"subject":"owner"}),
    ("list_projects",{"workspace_id":W,"company_id":C,"url":"https://example.com"}),
    ("list_workspaces",{"token":"fake"}),
    ("get_project",{"workspace_id":W,"project_id":P,"method":"DELETE"}),
    ("list_my_tasks",{"workspace_id":W,"limit":101}),
    ("list_my_tasks",{"workspace_id":W,"limit":"10"}),
    ("create_project",{"workspace_id":W}),
    ("archive_task",{"workspace_id":W}),
])
def test_invalid_or_write_arguments_never_reach_api(name,args):
    def forbidden(*a):
        pytest.fail("Unexpected API request")
    with pytest.raises((ValueError,ValidationError)):
        call_read_tool(name,args,scopes=READ,get_api=forbidden)

def test_missing_scope_fails_closed():
    def forbidden(*a):
        pytest.fail("Unexpected API request")
    with pytest.raises(PermissionError):
        call_read_tool("list_workspaces",{},scopes=frozenset(),get_api=forbidden)

def test_api_permission_error_is_not_replaced_with_demo_or_privileged_retry():
    def denied(path,query):
        raise PermissionError("Denied by API")
    with pytest.raises(PermissionError,match="Denied by API"):
        call_read_tool("get_project",{"workspace_id":W,"project_id":P},scopes=READ,get_api=denied)
