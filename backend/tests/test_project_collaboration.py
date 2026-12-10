"""Two-user collaboration tests; only synthetic identities and projects."""
from uuid import uuid4

from app.main import app
from app.security import Principal, get_principal
from test_api import cleanup, make_client


def sign_in(subject: str):
    app.dependency_overrides[get_principal] = lambda: Principal(subject=subject)


def test_father_sees_only_one_shared_project_and_can_edit_its_tasks():
    client, wid, _, engine = make_client()
    dad = str(uuid4())
    stranger = str(uuid4())
    try:
        company = client.post(f"/v1/workspaces/{wid}/companies",
                              json={"name": "EVO Studios"}).json()
        other_company = client.post(f"/v1/workspaces/{wid}/companies",
                                    json={"name": "Private Company"}).json()
        p_shared = client.post(f"/v1/workspaces/{wid}/projects",
                               json={"company_id":company["id"],"name":"Shared"}).json()
        p_private = client.post(f"/v1/workspaces/{wid}/projects",
                                json={"company_id":company["id"],"name":"Only owner"}).json()
        client.post(f"/v1/workspaces/{wid}/projects",
                    json={"company_id":other_company["id"],"name":"Secret"})
        task = client.post(f"/v1/workspaces/{wid}/tasks",
                           json={"project_id":p_shared["id"],"title":"A shared task"}).json()
        assert client.post(f"/v1/workspaces/{wid}/members",
                           json={"subject":dad,"role":"editor"}).status_code == 201
        assert client.post(f"/v1/workspaces/{wid}/projects/{p_shared['id']}/members",
                           json={"subject":stranger,"role":"editor"}).status_code == 422
        grant = client.post(f"/v1/workspaces/{wid}/projects/{p_shared['id']}/members",
                            json={"subject":dad,"role":"editor"})
        assert grant.status_code == 201, grant.text
        assert grant.json()["granted_by"] == "owner"
        sign_in(dad)
        assert client.get(f"/v1/workspaces/{wid}/companies").json() == []
        assert [p["name"] for p in client.get(
            f"/v1/workspaces/{wid}/shared-projects").json()] == ["Shared"]
        assert [p["name"] for p in client.get(
            f"/v1/workspaces/{wid}/projects?company_id={company['id']}").json()] == ["Shared"]
        assert client.get(f"/v1/workspaces/{wid}/projects?company_id={other_company['id']}").json() == []
        assert client.get(f"/v1/workspaces/{wid}/clients?company_id={company['id']}").status_code == 403
        assert client.get(f"/v1/workspaces/{wid}/proposals?company_id={company['id']}").status_code == 403
        assert client.post(f"/v1/workspaces/{wid}/projects",
                           json={"company_id":company["id"],"name":"Forbidden"}).status_code == 403
        assert client.get(f"/v1/workspaces/{wid}/tasks?project_id={p_shared['id']}").json()[0]["id"] == task["id"]
        assert client.post(f"/v1/workspaces/{wid}/tasks",
                           json={"project_id":p_shared["id"],"title":"Dad's task"}).status_code == 201
        assert client.patch(f"/v1/workspaces/{wid}/tasks/{task['id']}",
                            json={"status":"doing"}).status_code == 200
        assert client.get(f"/v1/workspaces/{wid}/tasks?project_id={p_private['id']}").status_code == 403
        assert client.patch(f"/v1/workspaces/{wid}/projects/{p_private['id']}",
                            json={"name":"Leaked"}).status_code == 403
        assert client.get(f"/v1/workspaces/{wid}/members").status_code == 403
        assert client.get(f"/v1/workspaces/{wid}/projects/{p_shared['id']}/members").status_code == 403
        sign_in("owner")
        assert client.delete(f"/v1/workspaces/{wid}/projects/{p_shared['id']}/members/{dad}").status_code == 204
        sign_in(dad)
        assert client.get(f"/v1/workspaces/{wid}/shared-projects").json() == []
        assert client.get(f"/v1/workspaces/{wid}/tasks?project_id={p_shared['id']}").status_code == 403
    finally:
        cleanup(engine)


def test_viewer_share_is_readonly_and_workspace_removal_revokes_every_grant():
    client, wid, _, engine = make_client()
    dad = str(uuid4())
    viewer = str(uuid4())
    try:
        company = client.post(f"/v1/workspaces/{wid}/companies",json={"name":"EVO"}).json()
        project = client.post(f"/v1/workspaces/{wid}/projects",json={
            "company_id":company["id"],"name":"Shared"}).json()
        client.post(f"/v1/workspaces/{wid}/members",json={"subject":dad,"role":"editor"})
        client.post(f"/v1/workspaces/{wid}/members",json={"subject":viewer,"role":"viewer"})
        assert client.post(f"/v1/workspaces/{wid}/projects/{project['id']}/members",
                           json={"subject":viewer,"role":"editor"}).status_code == 422
        assert client.post(f"/v1/workspaces/{wid}/projects/{project['id']}/members",
                           json={"subject":viewer,"role":"viewer"}).status_code == 201
        sign_in(viewer)
        assert client.get(f"/v1/workspaces/{wid}/shared-projects").status_code == 200
        assert client.post(f"/v1/workspaces/{wid}/tasks",
                           json={"project_id":project["id"],"title":"Cannot edit"}).status_code == 403
        sign_in("owner")
        assert client.post(f"/v1/workspaces/{wid}/projects/{project['id']}/members",
                           json={"subject":dad,"role":"viewer"}).status_code == 201
        sign_in(dad)
        assert client.get(f"/v1/workspaces/{wid}/shared-projects").status_code == 200
        assert client.patch(f"/v1/workspaces/{wid}/projects/{project['id']}",
                            json={"stage":"active"}).status_code == 403
        sign_in("owner")
        assert client.delete(f"/v1/workspaces/{wid}/members/{dad}").status_code == 204
        assert client.post(f"/v1/workspaces/{wid}/members",
                           json={"subject":dad,"role":"editor"}).status_code == 201
        sign_in(dad)
        assert client.get(f"/v1/workspaces/{wid}/shared-projects").json() == []
    finally:
        cleanup(engine)


def test_project_and_task_roundtrip_respects_project_sharing_and_revocation():
    client, wid, _, engine = make_client()
    editor, viewer = str(uuid4()), str(uuid4())
    base = f"/v1/workspaces/{wid}"
    try:
        company = client.post(base + "/companies", json={"name": "Synthetic"}).json()
        project = client.post(base + "/projects", json={
            "company_id": company["id"], "name": "Initial",
            "description": "Before", "priority": "normal"
        }).json()
        private = client.post(base + "/projects", json={
            "company_id": company["id"], "name": "Private"
        }).json()
        task = client.post(base + "/tasks", json={
            "project_id": project["id"], "title": "Initial task"
        }).json()
        project_url = base + "/projects/" + project["id"]
        task_url = base + "/tasks/" + task["id"]
        for subject, role in [(editor, "editor"), (viewer, "viewer")]:
            assert client.post(base + "/members", json={"subject": subject, "role": role}).status_code == 201
            assert client.post(project_url + "/members", json={"subject": subject, "role": role}).status_code == 201

        sign_in(editor)
        assert client.get(project_url).json()["name"] == "Initial"
        assert client.get(task_url).json()["title"] == "Initial task"
        assert client.get(base + "/projects/" + private["id"]).status_code == 403
        patch = {"name": "Revised", "description": "After", "stage": "active",
                 "priority": "high", "due_date": "2027-01-15"}
        edited = client.patch(project_url, json=patch)
        assert edited.status_code == 200, edited.text
        notes_url = base + "/project-details/" + project["id"]
        assert client.patch(notes_url, json={"brief": "Synthetic brief", "notes": "First note"}).status_code == 200
        assert client.patch(notes_url, json={"notes": "Revised note"}).status_code == 200
        assert client.patch(notes_url, json={"notes": None}).status_code == 422
        assert client.patch(notes_url, json={"priority": "low"}).status_code == 422
        saved_details = client.get(notes_url).json()
        assert saved_details["brief"] == "Synthetic brief"
        assert saved_details["notes"] == "Revised note"
        assert saved_details["priority"] == "high"
        task_patch = {"title": "Revised task", "status": "doing", "due_date": "2027-01-14"}
        edited_task = client.patch(task_url, json=task_patch)
        assert edited_task.status_code == 200, edited_task.text

        sign_in("owner")
        for key, value in patch.items():
            assert client.get(project_url).json()[key] == value
        for key, value in task_patch.items():
            assert client.get(task_url).json()[key] == value

        sign_in(viewer)
        assert client.get(project_url).json()["name"] == "Revised"
        assert client.get(task_url).json()["status"] == "doing"
        assert client.patch(project_url, json={"name": "Forbidden"}).status_code == 403
        assert client.patch(task_url, json={"status": "done"}).status_code == 403
        assert client.get(notes_url).json()["brief"] == "Synthetic brief"
        assert client.patch(notes_url, json={"brief": "Forbidden"}).status_code == 403

        sign_in("owner")
        assert client.delete(project_url + "/members/" + editor).status_code == 204
        sign_in(editor)
        assert client.get(project_url).status_code == 403
        assert client.get(task_url).status_code == 403
        assert client.get(notes_url).status_code == 403
        assert client.patch(task_url, json={"status": "done"}).status_code == 403
    finally:
        cleanup(engine)


def test_task_assignment_requires_owner_and_project_write_access():
    client, wid, _, engine = make_client()
    editor, reader, unrelated = (str(uuid4()) for _ in range(3))
    base = f"/v1/workspaces/{wid}"
    try:
        company = client.post(base + "/companies", json={"name":"Team"}).json()
        project = client.post(base + "/projects", json={"company_id":company["id"],"name":"Work"}).json()
        purl = base + "/projects/" + project["id"]
        for subject in (editor, reader, unrelated):
            assert client.post(base + "/members", json={"subject":subject,"role":"editor"}).status_code == 201
        for subject, role in ((editor,"editor"),(reader,"viewer")):
            assert client.post(purl + "/members",json={"subject":subject,"role":role}).status_code == 201
        assert {m["subject"] for m in client.get(purl + "/task-assignees").json()} == {"owner",editor}
        for subject in (reader, unrelated, "other"):
            assert client.post(base + "/tasks",json={"project_id":project["id"],"title":"Test","assignee_subject":subject}).status_code == 422
        response = client.post(base + "/tasks",json={"project_id":project["id"],"title":"Assigned","assignee_subject":editor})
        assert response.status_code == 201, response.text
        task = response.json()
        assert task["assignee_subject"] == editor
        turl = base + "/tasks/" + task["id"]
        sign_in(editor)
        assert client.get(turl).json()["assignee_subject"] == editor
        assert client.get(purl + "/task-assignees").status_code == 403
        assert client.patch(turl,json={"assignee_subject":None}).status_code == 403
        assert client.patch(turl,json={"status":"doing"}).status_code == 200
        sign_in("owner")
        assert client.delete(purl + "/members/" + editor).status_code == 204
        sign_in(editor)
        assert client.get(turl).status_code == 403
        sign_in("owner")
        assert client.patch(turl,json={"assignee_subject":None}).json()["assignee_subject"] is None
    finally:
        cleanup(engine)


def test_my_tasks_only_open_assigned_and_currently_writable_in_priority_order():
    client, wid, other_wid, engine = make_client()
    editor = str(uuid4())
    base = f"/v1/workspaces/{wid}"
    try:
        company = client.post(base + "/companies", json={"name":"Team"}).json()
        project = client.post(base + "/projects", json={"company_id":company["id"],"name":"Work"}).json()
        purl = base + "/projects/" + project["id"]
        assert client.post(base + "/members",json={"subject":editor,"role":"editor"}).status_code == 201
        assert client.post(purl + "/members",json={"subject":editor,"role":"editor"}).status_code == 201
        def task(title, priority, subject=editor, due=None):
            result = client.post(base + "/tasks",json={"project_id":project["id"],"title":title,
                "priority":priority,"assignee_subject":subject,"due_date":due})
            assert result.status_code == 201, result.text
            return result.json()
        late = task("High later","high",due="2027-02-01")
        early = task("High earlier","high",due="2027-01-01")
        critical = task("Critical","critical")
        done = task("Done","critical")
        task("Owner only","critical","owner")
        task("Unassigned","critical",None)
        assert client.patch(base + "/tasks/" + done["id"],json={"status":"done"}).status_code == 200
        assert client.patch(base + "/tasks/" + late["id"],json={"priority":None}).status_code == 422
        assert client.patch(base + "/tasks/" + late["id"],json={"priority":"invalid"}).status_code == 422
        sign_in(editor)
        result = client.get(base + "/my-tasks")
        assert result.status_code == 200, result.text
        assert [row["id"] for row in result.json()] == [critical["id"],early["id"],late["id"]]
        assert all(row["project_name"] == "Work" for row in result.json())
        assert [row["id"] for row in client.get(base + "/my-tasks?limit=1&offset=1").json()] == [early["id"]]
        assert client.get(base + "/my-tasks?limit=101").status_code == 422
        assert client.get(f"/v1/workspaces/{other_wid}/my-tasks").status_code == 403
        assert client.patch(base + "/tasks/" + late["id"],json={"priority":"low"}).json()["priority"] == "low"
        sign_in("owner")
        assert [row["title"] for row in client.get(base + "/my-tasks").json()] == ["Owner only"]
        assert client.delete(purl + "/members/" + editor).status_code == 204
        assert client.post(purl + "/members",json={"subject":editor,"role":"viewer"}).status_code == 201
        sign_in(editor)
        assert client.get(base + "/my-tasks").json() == []
    finally:
        cleanup(engine)


def test_archive_is_reversible_owner_only_and_excluded_from_personal_backlog():
    client, wid, _, engine = make_client()
    editor = str(uuid4())
    base = f"/v1/workspaces/{wid}"
    try:
        company = client.post(base + "/companies",json={"name":"Archive test"}).json()
        project = client.post(base + "/projects",json={"company_id":company["id"],"name":"Work"}).json()
        purl = base + "/projects/" + project["id"]
        assert client.post(base + "/members",json={"subject":editor,"role":"editor"}).status_code == 201
        assert client.post(purl + "/members",json={"subject":editor,"role":"editor"}).status_code == 201
        task = client.post(base + "/tasks",json={"project_id":project["id"],"title":"Keep me","assignee_subject":editor}).json()
        turl = base + "/tasks/" + task["id"]
        sign_in(editor)
        assert client.put(purl + "/archive",json={"archived":True}).status_code == 403
        assert client.put(turl + "/archive",json={"archived":True}).status_code == 403
        assert len(client.get(base + "/my-tasks").json()) == 1
        sign_in("owner")
        archived = client.put(turl + "/archive",json={"archived":True})
        assert archived.status_code == 200, archived.text
        stamp = archived.json()["archived_at"]
        assert stamp
        assert client.put(turl + "/archive",json={"archived":True}).json()["archived_at"] == stamp
        assert client.get(base + "/tasks",params={"project_id":project["id"]}).json() == []
        assert client.get(base + "/tasks",params={"project_id":project["id"],"include_archived":True}).json()[0]["id"] == task["id"]
        sign_in(editor)
        assert client.get(base + "/my-tasks").json() == []
        sign_in("owner")
        assert client.put(turl + "/archive",json={"archived":False}).json()["archived_at"] is None
        assert client.put(purl + "/archive",json={"archived":True}).json()["archived_at"]
        assert client.get(base + "/projects",params={"company_id":company["id"]}).json() == []
        assert client.get(base + "/projects",params={"company_id":company["id"],"include_archived":True}).json()[0]["id"] == project["id"]
        sign_in(editor)
        assert client.get(base + "/shared-projects").json() == []
        assert client.get(base + "/shared-projects?include_archived=true").json()[0]["id"] == project["id"]
        assert client.get(base + "/my-tasks").json() == []
        sign_in("owner")
        assert client.put(purl + "/archive",json={"archived":False}).json()["archived_at"] is None
        sign_in(editor)
        assert client.get(base + "/my-tasks").json()[0]["id"] == task["id"]
    finally:
        cleanup(engine)


def test_client_directory_update_and_project_link_permissions():
    client, wid, _, engine = make_client()
    editor, viewer = str(uuid4()), str(uuid4())
    base = f"/v1/workspaces/{wid}"
    try:
        company = client.post(base + "/companies",json={"name":"CRM"}).json()
        other = client.post(base + "/companies",json={"name":"Other"}).json()
        row = client.post(base + "/clients",json={"company_id":company["id"],"name":"Customer"}).json()
        foreign = client.post(base + "/clients",json={"company_id":other["id"],"name":"Foreign"}).json()
        project = client.post(base + "/projects",json={"company_id":company["id"],"name":"Work"}).json()
        purl = base + "/projects/" + project["id"]
        curl = base + "/clients/" + row["id"]
        assert client.patch(curl,json={"contact_name":"Contact","notes":"Saved"}).json()["notes"] == "Saved"
        assert client.patch(curl,json={"company_id":other["id"]}).status_code == 422
        assert client.patch(curl,json={"name":None}).status_code == 422
        assert client.patch(purl,json={"client_id":foreign["id"]}).status_code == 422
        assert client.patch(purl,json={"client_id":row["id"]}).json()["client_id"] == row["id"]
        for subject, role in ((editor,"editor"),(viewer,"viewer")):
            assert client.post(base + "/members",json={"subject":subject,"role":role}).status_code == 201
            assert client.post(purl + "/members",json={"subject":subject,"role":role}).status_code == 201
        sign_in(editor)
        assert client.patch(curl,json={"notes":"Forbidden"}).status_code in (403,404)
        assert client.patch(purl,json={"client_id":None}).status_code in (403,404)
        assert client.patch(purl,json={"stage":"active"}).status_code == 200
        sign_in(viewer)
        assert client.patch(purl,json={"stage":"waiting"}).status_code == 403
        sign_in("owner")
        assert client.patch(purl,json={"client_id":None}).json()["client_id"] is None
        assert client.get(base + "/clients",params={"company_id":company["id"]}).json()[0]["contact_name"] == "Contact"
    finally:
        cleanup(engine)
