-- 010: project-level collaboration; no implicit company/client visibility.
-- App authenticates a real JWT and sets app.subject + app.authorized_workspace
-- only after verifying workspace membership. Do not provision users by guesswork.
BEGIN;

CREATE SCHEMA IF NOT EXISTS autonomous_os_internal;
REVOKE ALL ON SCHEMA autonomous_os_internal FROM PUBLIC;
GRANT USAGE ON SCHEMA autonomous_os_internal TO autonomous_os_api;

CREATE TABLE IF NOT EXISTS public.evo_project_memberships (
  project_id uuid NOT NULL REFERENCES public.evo_projects(id) ON DELETE CASCADE,
  subject varchar(255) NOT NULL,
  role varchar(20) NOT NULL CHECK(role IN ('editor','viewer')),
  granted_by varchar(255) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(project_id,subject)
);
CREATE INDEX IF NOT EXISTS ix_evo_project_memberships_subject
  ON public.evo_project_memberships(subject,project_id);
ALTER TABLE public.evo_project_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evo_project_memberships FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.evo_project_memberships FROM PUBLIC;
DO $revoke$
DECLARE r text;
BEGIN
  FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role') LOOP
    EXECUTE format('REVOKE ALL ON TABLE public.evo_project_memberships FROM %I',r);
  END LOOP;
END $revoke$;
GRANT SELECT, INSERT, DELETE ON public.evo_project_memberships TO autonomous_os_api;

-- All helpers use only server-validated session settings. They have no user-
-- supplied subject or workspace argument and are not callable by browser roles.
CREATE OR REPLACE FUNCTION autonomous_os_internal.can_manage_workspace(p_workspace uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT p_workspace=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
    AND EXISTS (
      SELECT 1 FROM public.evo_memberships m
      WHERE m.workspace_id=p_workspace
        AND m.subject=current_setting('app.subject',true)
        AND m.role='owner'
    );
$$;

-- For SELECT policies on rows being INSERTed with RETURNING, do not look
-- the new row up by ID: a STABLE helper can see only the statement snapshot.
-- Authorize using the candidate row's workspace/company columns instead.
CREATE OR REPLACE FUNCTION autonomous_os_internal.can_company_row(
  p_company uuid, p_workspace uuid, p_write boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT p_workspace=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
    AND EXISTS (
      SELECT 1 FROM public.evo_memberships m
      WHERE m.workspace_id=p_workspace
        AND m.subject=current_setting('app.subject',true)
        AND (
          m.role='owner'
          OR ((m.role <> 'viewer' OR NOT p_write) AND EXISTS (
            SELECT 1 FROM public.evo_company_memberships g
            WHERE g.company_id=p_company AND g.subject=m.subject
              AND (g.role='editor' OR NOT p_write)
          ))
        )
    );
$$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.can_project_row(
  p_project uuid, p_company uuid, p_write boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.evo_companies c
    JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
    WHERE c.id=p_company
      AND c.workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
      AND m.subject=current_setting('app.subject',true)
      AND (
        m.role='owner'
        OR ((m.role <> 'viewer' OR NOT p_write) AND (
          EXISTS (SELECT 1 FROM public.evo_company_memberships cm
                  WHERE cm.company_id=c.id AND cm.subject=m.subject
                    AND (cm.role='editor' OR NOT p_write))
          OR EXISTS (SELECT 1 FROM public.evo_project_memberships pm
                     WHERE pm.project_id=p_project AND pm.subject=m.subject
                       AND (pm.role='editor' OR NOT p_write))
        ))
      )
  );
$$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.can_company(p_company uuid, p_write boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.evo_companies c
    JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
    WHERE c.id=p_company
      AND c.workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
      AND m.subject=current_setting('app.subject',true)
      AND (
        m.role='owner'
        OR (m.role <> 'viewer' OR NOT p_write) AND EXISTS(
          SELECT 1 FROM public.evo_company_memberships g
          WHERE g.company_id=c.id AND g.subject=m.subject
            AND (g.role='editor' OR NOT p_write)
        )
      )
  );
$$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.can_project(p_project uuid, p_write boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.evo_projects p
    JOIN public.evo_companies c ON c.id=p.company_id
    JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
    WHERE p.id=p_project
      AND c.workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
      AND m.subject=current_setting('app.subject',true)
      AND (
        m.role='owner'
        OR (
          (m.role <> 'viewer' OR NOT p_write)
          AND (
            EXISTS (SELECT 1 FROM public.evo_company_memberships cm
                    WHERE cm.company_id=c.id AND cm.subject=m.subject
                      AND (cm.role='editor' OR NOT p_write))
            OR EXISTS (SELECT 1 FROM public.evo_project_memberships pm
                       WHERE pm.project_id=p.id AND pm.subject=m.subject
                         AND (pm.role='editor' OR NOT p_write))
          )
        )
      )
  );
$$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.can_manage_shares(p_project uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.evo_projects p
    JOIN public.evo_companies c ON c.id=p.company_id
    JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
    WHERE p.id=p_project
      AND c.workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
      AND m.subject=current_setting('app.subject',true)
      AND m.role='owner'
  );
$$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.validate_project_share()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE target_role text;
BEGIN
  SELECT m.role INTO target_role
  FROM public.evo_projects p
  JOIN public.evo_companies c ON c.id=p.company_id
  JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
  WHERE p.id=NEW.project_id AND m.subject=NEW.subject;
  IF target_role IS NULL THEN
    RAISE EXCEPTION 'Project invitee must be an existing workspace member' USING ERRCODE='23514';
  END IF;
  IF NEW.role='editor' AND target_role='viewer' THEN
    RAISE EXCEPTION 'Viewer workspace members cannot become project editors' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS evo_validate_project_share ON public.evo_project_memberships;
CREATE TRIGGER evo_validate_project_share
  BEFORE INSERT OR UPDATE ON public.evo_project_memberships
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.validate_project_share();

REVOKE ALL ON FUNCTION autonomous_os_internal.can_manage_workspace(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.can_company(uuid,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.can_company_row(uuid,uuid,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.can_project_row(uuid,uuid,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.can_project(uuid,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.can_manage_shares(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION autonomous_os_internal.validate_project_share() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION autonomous_os_internal.can_manage_workspace(uuid),
  autonomous_os_internal.can_company(uuid,boolean),
  autonomous_os_internal.can_company_row(uuid,uuid,boolean),
  autonomous_os_internal.can_project_row(uuid,uuid,boolean),
  autonomous_os_internal.can_project(uuid,boolean),
  autonomous_os_internal.can_manage_shares(uuid) TO autonomous_os_api;

DROP POLICY IF EXISTS evo_api_project_share ON public.evo_project_memberships;
DROP POLICY IF EXISTS evo_api_project_share_select ON public.evo_project_memberships;
CREATE POLICY evo_api_project_share_select ON public.evo_project_memberships
  FOR SELECT TO autonomous_os_api
  USING (subject=(SELECT current_setting('app.subject',true))
         OR autonomous_os_internal.can_manage_shares(project_id));
DROP POLICY IF EXISTS evo_api_project_share_insert ON public.evo_project_memberships;
CREATE POLICY evo_api_project_share_insert ON public.evo_project_memberships
  FOR INSERT TO autonomous_os_api
  WITH CHECK (autonomous_os_internal.can_manage_shares(project_id));
DROP POLICY IF EXISTS evo_api_project_share_delete ON public.evo_project_memberships;
CREATE POLICY evo_api_project_share_delete ON public.evo_project_memberships
  FOR DELETE TO autonomous_os_api
  USING (autonomous_os_internal.can_manage_shares(project_id));


-- The API owner can enroll only an already-authenticated provider subject.
-- Initial owner bootstrap is performed separately by a trusted operator.
GRANT INSERT, DELETE ON public.evo_memberships TO autonomous_os_api;
DROP POLICY IF EXISTS evo_api_scope ON public.evo_memberships;
DROP POLICY IF EXISTS evo_api_members_select ON public.evo_memberships;
CREATE POLICY evo_api_members_select ON public.evo_memberships
  FOR SELECT TO autonomous_os_api
  USING (subject=(SELECT current_setting('app.subject',true))
         OR autonomous_os_internal.can_manage_workspace(workspace_id));
DROP POLICY IF EXISTS evo_api_members_insert ON public.evo_memberships;
CREATE POLICY evo_api_members_insert ON public.evo_memberships
  FOR INSERT TO autonomous_os_api
  WITH CHECK (role IN ('editor','viewer')
              AND autonomous_os_internal.can_manage_workspace(workspace_id));
DROP POLICY IF EXISTS evo_api_members_delete ON public.evo_memberships;
CREATE POLICY evo_api_members_delete ON public.evo_memberships
  FOR DELETE TO autonomous_os_api
  USING (role <> 'owner'
         AND autonomous_os_internal.can_manage_workspace(workspace_id));

-- Company visibility stays tied to company grants. A project guest never sees
-- its company's other clients, proposals, employees or unrelated projects.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_companies;
DROP POLICY IF EXISTS evo_api_company_select ON public.evo_companies;
CREATE POLICY evo_api_company_select ON public.evo_companies
  FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company_row(id,workspace_id,false));
DROP POLICY IF EXISTS evo_api_company_insert ON public.evo_companies;
CREATE POLICY evo_api_company_insert ON public.evo_companies
  FOR INSERT TO autonomous_os_api
  WITH CHECK (autonomous_os_internal.can_manage_workspace(workspace_id));
DROP POLICY IF EXISTS evo_api_company_update ON public.evo_companies;
CREATE POLICY evo_api_company_update ON public.evo_companies
  FOR UPDATE TO autonomous_os_api
  USING (autonomous_os_internal.can_company_row(id,workspace_id,true))
  WITH CHECK (autonomous_os_internal.can_company_row(id,workspace_id,true));
DROP POLICY IF EXISTS evo_api_company_delete ON public.evo_companies;
CREATE POLICY evo_api_company_delete ON public.evo_companies
  FOR DELETE TO autonomous_os_api
  USING (autonomous_os_internal.can_company_row(id,workspace_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_projects;
DROP POLICY IF EXISTS evo_api_project_select ON public.evo_projects;
CREATE POLICY evo_api_project_select ON public.evo_projects
  FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_project_row(id,company_id,false));
DROP POLICY IF EXISTS evo_api_project_insert ON public.evo_projects;
CREATE POLICY evo_api_project_insert ON public.evo_projects
  FOR INSERT TO autonomous_os_api
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));
DROP POLICY IF EXISTS evo_api_project_update ON public.evo_projects;
CREATE POLICY evo_api_project_update ON public.evo_projects
  FOR UPDATE TO autonomous_os_api
  USING (autonomous_os_internal.can_project_row(id,company_id,true))
  WITH CHECK (autonomous_os_internal.can_project_row(id,company_id,true));
DROP POLICY IF EXISTS evo_api_project_delete ON public.evo_projects;
CREATE POLICY evo_api_project_delete ON public.evo_projects
  FOR DELETE TO autonomous_os_api
  USING (autonomous_os_internal.can_project_row(id,company_id,true));

-- Project descendants must not become writable to viewers via FOR ALL policies.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_tasks;
DROP POLICY IF EXISTS evo_api_task_select ON public.evo_tasks;
CREATE POLICY evo_api_task_select ON public.evo_tasks FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,false));
DROP POLICY IF EXISTS evo_api_task_insert ON public.evo_tasks;
CREATE POLICY evo_api_task_insert ON public.evo_tasks FOR INSERT TO autonomous_os_api
  WITH CHECK (autonomous_os_internal.can_project(project_id,true));
DROP POLICY IF EXISTS evo_api_task_update ON public.evo_tasks;
CREATE POLICY evo_api_task_update ON public.evo_tasks FOR UPDATE TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,true))
  WITH CHECK (autonomous_os_internal.can_project(project_id,true));
DROP POLICY IF EXISTS evo_api_task_delete ON public.evo_tasks;
CREATE POLICY evo_api_task_delete ON public.evo_tasks FOR DELETE TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_project_details;
DROP POLICY IF EXISTS evo_api_details_select ON public.evo_project_details;
CREATE POLICY evo_api_details_select ON public.evo_project_details FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,false));
DROP POLICY IF EXISTS evo_api_details_write ON public.evo_project_details;
CREATE POLICY evo_api_details_write ON public.evo_project_details FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,true))
  WITH CHECK (autonomous_os_internal.can_project(project_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_deliverables;
DROP POLICY IF EXISTS evo_api_deliverable_select ON public.evo_deliverables;
CREATE POLICY evo_api_deliverable_select ON public.evo_deliverables FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,false));
DROP POLICY IF EXISTS evo_api_deliverable_write ON public.evo_deliverables;
CREATE POLICY evo_api_deliverable_write ON public.evo_deliverables FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,true))
  WITH CHECK (autonomous_os_internal.can_project(project_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_software_roadmaps;
DROP POLICY IF EXISTS evo_api_roadmap_select ON public.evo_software_roadmaps;
CREATE POLICY evo_api_roadmap_select ON public.evo_software_roadmaps FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,false));
DROP POLICY IF EXISTS evo_api_roadmap_write ON public.evo_software_roadmaps;
CREATE POLICY evo_api_roadmap_write ON public.evo_software_roadmaps FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_project(project_id,true))
  WITH CHECK (autonomous_os_internal.can_project(project_id,true));

-- Company-scoped records: visibility is not permission to write.
-- Apply distinct policies even when the HTTP layer already checks permissions.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_clients;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_clients;
CREATE POLICY evo_api_company_read ON public.evo_clients FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_clients;
CREATE POLICY evo_api_company_write ON public.evo_clients FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_missions;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_missions;
CREATE POLICY evo_api_company_read ON public.evo_missions FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_missions;
CREATE POLICY evo_api_company_write ON public.evo_missions FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_departments;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_departments;
CREATE POLICY evo_api_company_read ON public.evo_departments FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_departments;
CREATE POLICY evo_api_company_write ON public.evo_departments FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_brand_sheets;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_brand_sheets;
CREATE POLICY evo_api_company_read ON public.evo_brand_sheets FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_brand_sheets;
CREATE POLICY evo_api_company_write ON public.evo_brand_sheets FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_proposals;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_proposals;
CREATE POLICY evo_api_company_read ON public.evo_proposals FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_proposals;
CREATE POLICY evo_api_company_write ON public.evo_proposals FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_documents;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_documents;
CREATE POLICY evo_api_company_read ON public.evo_documents FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_documents;
CREATE POLICY evo_api_company_write ON public.evo_documents FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_software_products;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_software_products;
CREATE POLICY evo_api_company_read ON public.evo_software_products FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_software_products;
CREATE POLICY evo_api_company_write ON public.evo_software_products FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_proposal_templates;
DROP POLICY IF EXISTS evo_api_company_read ON public.evo_proposal_templates;
CREATE POLICY evo_api_company_read ON public.evo_proposal_templates FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,false));
DROP POLICY IF EXISTS evo_api_company_write ON public.evo_proposal_templates;
CREATE POLICY evo_api_company_write ON public.evo_proposal_templates FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_company(company_id,true))
  WITH CHECK (autonomous_os_internal.can_company(company_id,true));

-- Only the owner may administer company grants. A non-owner needs to
-- read their own grant for the API's explicit authorize_company check.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_company_memberships;
DROP POLICY IF EXISTS evo_api_company_grant_read ON public.evo_company_memberships;
CREATE POLICY evo_api_company_grant_read ON public.evo_company_memberships FOR SELECT TO autonomous_os_api
  USING (subject=(SELECT current_setting('app.subject',true))
    OR EXISTS (SELECT 1 FROM public.evo_companies c WHERE c.id=company_id
      AND autonomous_os_internal.can_manage_workspace(c.workspace_id)));
DROP POLICY IF EXISTS evo_api_company_grant_insert ON public.evo_company_memberships;
CREATE POLICY evo_api_company_grant_insert ON public.evo_company_memberships FOR INSERT TO autonomous_os_api
  WITH CHECK (EXISTS (
    SELECT 1 FROM public.evo_companies c
    JOIN public.evo_memberships m ON m.workspace_id=c.workspace_id
    WHERE c.id=company_id AND m.subject=evo_company_memberships.subject
      AND autonomous_os_internal.can_manage_workspace(c.workspace_id)));
DROP POLICY IF EXISTS evo_api_company_grant_delete ON public.evo_company_memberships;
CREATE POLICY evo_api_company_grant_delete ON public.evo_company_memberships FOR DELETE TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_companies c WHERE c.id=company_id
    AND autonomous_os_internal.can_manage_workspace(c.workspace_id)));

-- Preserve append-only audit events and bind the recorded actor to the
-- authenticated session. A collaborator cannot read another actor's log.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_audit_events;
DROP POLICY IF EXISTS evo_api_audit_read ON public.evo_audit_events;
CREATE POLICY evo_api_audit_read ON public.evo_audit_events FOR SELECT TO autonomous_os_api
  USING (autonomous_os_internal.can_manage_workspace(workspace_id)
    OR (workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
      AND actor_subject=current_setting('app.subject',true)
      AND EXISTS (SELECT 1 FROM public.evo_memberships m
        WHERE m.workspace_id=evo_audit_events.workspace_id AND m.subject=evo_audit_events.actor_subject)));
DROP POLICY IF EXISTS evo_api_audit_insert ON public.evo_audit_events;
CREATE POLICY evo_api_audit_insert ON public.evo_audit_events FOR INSERT TO autonomous_os_api
  WITH CHECK (workspace_id=NULLIF(current_setting('app.authorized_workspace',true),'')::uuid
    AND actor_subject=current_setting('app.subject',true)
    AND EXISTS (SELECT 1 FROM public.evo_memberships m
      WHERE m.workspace_id=evo_audit_events.workspace_id AND m.subject=evo_audit_events.actor_subject
        AND m.role IN ('owner','editor')));

-- Inherit company ACL for nested business records, not just parent visibility.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_software_phases;
DROP POLICY IF EXISTS evo_api_child_read ON public.evo_software_phases;
CREATE POLICY evo_api_child_read ON public.evo_software_phases FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_software_products p WHERE p.id=evo_software_phases.software_id
    AND autonomous_os_internal.can_company(p.company_id,false)));
DROP POLICY IF EXISTS evo_api_child_write ON public.evo_software_phases;
CREATE POLICY evo_api_child_write ON public.evo_software_phases FOR ALL TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_software_products p WHERE p.id=evo_software_phases.software_id
    AND autonomous_os_internal.can_company(p.company_id,true)))
  WITH CHECK (EXISTS (SELECT 1 FROM public.evo_software_products p WHERE p.id=evo_software_phases.software_id
    AND autonomous_os_internal.can_company(p.company_id,true)));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_software_milestones;
DROP POLICY IF EXISTS evo_api_child_read ON public.evo_software_milestones;
CREATE POLICY evo_api_child_read ON public.evo_software_milestones FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_software_phases ph JOIN public.evo_software_products p ON p.id=ph.software_id WHERE ph.id=evo_software_milestones.phase_id
    AND autonomous_os_internal.can_company(p.company_id,false)));
DROP POLICY IF EXISTS evo_api_child_write ON public.evo_software_milestones;
CREATE POLICY evo_api_child_write ON public.evo_software_milestones FOR ALL TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_software_phases ph JOIN public.evo_software_products p ON p.id=ph.software_id WHERE ph.id=evo_software_milestones.phase_id
    AND autonomous_os_internal.can_company(p.company_id,true)))
  WITH CHECK (EXISTS (SELECT 1 FROM public.evo_software_phases ph JOIN public.evo_software_products p ON p.id=ph.software_id WHERE ph.id=evo_software_milestones.phase_id
    AND autonomous_os_internal.can_company(p.company_id,true)));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_department_lessons;
DROP POLICY IF EXISTS evo_api_child_read ON public.evo_department_lessons;
CREATE POLICY evo_api_child_read ON public.evo_department_lessons FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_departments d WHERE d.id=evo_department_lessons.department_id
    AND autonomous_os_internal.can_company(d.company_id,false)));
DROP POLICY IF EXISTS evo_api_child_write ON public.evo_department_lessons;
CREATE POLICY evo_api_child_write ON public.evo_department_lessons FOR ALL TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_departments d WHERE d.id=evo_department_lessons.department_id
    AND autonomous_os_internal.can_company(d.company_id,true)))
  WITH CHECK (EXISTS (SELECT 1 FROM public.evo_departments d WHERE d.id=evo_department_lessons.department_id
    AND autonomous_os_internal.can_company(d.company_id,true)));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_proposal_line_items;
DROP POLICY IF EXISTS evo_api_child_read ON public.evo_proposal_line_items;
CREATE POLICY evo_api_child_read ON public.evo_proposal_line_items FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_proposals p WHERE p.id=evo_proposal_line_items.proposal_id
    AND autonomous_os_internal.can_company(p.company_id,false)));
DROP POLICY IF EXISTS evo_api_child_write ON public.evo_proposal_line_items;
CREATE POLICY evo_api_child_write ON public.evo_proposal_line_items FOR ALL TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_proposals p WHERE p.id=evo_proposal_line_items.proposal_id
    AND autonomous_os_internal.can_company(p.company_id,true)))
  WITH CHECK (EXISTS (SELECT 1 FROM public.evo_proposals p WHERE p.id=evo_proposal_line_items.proposal_id
    AND autonomous_os_internal.can_company(p.company_id,true)));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_software_acceptances;
DROP POLICY IF EXISTS evo_api_review_read ON public.evo_software_acceptances;
CREATE POLICY evo_api_review_read ON public.evo_software_acceptances FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_software_milestones m JOIN public.evo_software_phases ph ON ph.id=m.phase_id JOIN public.evo_software_products p ON p.id=ph.software_id
    WHERE m.id=evo_software_acceptances.milestone_id AND autonomous_os_internal.can_company(p.company_id,false)));
DROP POLICY IF EXISTS evo_api_review_insert ON public.evo_software_acceptances;
CREATE POLICY evo_api_review_insert ON public.evo_software_acceptances FOR INSERT TO autonomous_os_api
  WITH CHECK (reviewer_subject=current_setting('app.subject',true)
    AND EXISTS (SELECT 1 FROM public.evo_software_milestones m JOIN public.evo_software_phases ph ON ph.id=m.phase_id JOIN public.evo_software_products p ON p.id=ph.software_id
      JOIN public.evo_companies c ON c.id=p.company_id
      WHERE m.id=evo_software_acceptances.milestone_id AND autonomous_os_internal.can_manage_workspace(c.workspace_id)));

DROP POLICY IF EXISTS evo_api_scope ON public.evo_proposal_approval_snapshots;
DROP POLICY IF EXISTS evo_api_review_read ON public.evo_proposal_approval_snapshots;
CREATE POLICY evo_api_review_read ON public.evo_proposal_approval_snapshots FOR SELECT TO autonomous_os_api
  USING (EXISTS (SELECT 1 FROM public.evo_proposals p
    WHERE p.id=evo_proposal_approval_snapshots.proposal_id AND autonomous_os_internal.can_company(p.company_id,false)));
DROP POLICY IF EXISTS evo_api_review_insert ON public.evo_proposal_approval_snapshots;
CREATE POLICY evo_api_review_insert ON public.evo_proposal_approval_snapshots FOR INSERT TO autonomous_os_api
  WITH CHECK (approved_by=current_setting('app.subject',true)
    AND EXISTS (SELECT 1 FROM public.evo_proposals p
      JOIN public.evo_companies c ON c.id=p.company_id
      WHERE p.id=evo_proposal_approval_snapshots.proposal_id AND autonomous_os_internal.can_manage_workspace(c.workspace_id)));

-- Import mappings are administrative state, never general workspace data.
DROP POLICY IF EXISTS evo_api_scope ON public.evo_legacy_import_ids;
DROP POLICY IF EXISTS evo_api_import_owner ON public.evo_legacy_import_ids;
CREATE POLICY evo_api_import_owner ON public.evo_legacy_import_ids FOR ALL TO autonomous_os_api
  USING (autonomous_os_internal.can_manage_workspace(workspace_id))
  WITH CHECK (autonomous_os_internal.can_manage_workspace(workspace_id));

-- Task responsibility is metadata, not an access grant. Only the workspace
-- owner may change it, and new assignees must already have write access.
ALTER TABLE public.evo_tasks ADD COLUMN IF NOT EXISTS assignee_subject varchar(255);
CREATE INDEX IF NOT EXISTS ix_evo_tasks_assignee_subject ON public.evo_tasks(assignee_subject);

CREATE OR REPLACE FUNCTION autonomous_os_internal.validate_task_assignment()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $assignment$
DECLARE wid uuid;
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.assignee_subject IS NULL THEN RETURN NEW; END IF;
  ELSE
    IF NEW.assignee_subject IS NOT DISTINCT FROM OLD.assignee_subject
      AND NEW.project_id=OLD.project_id THEN RETURN NEW; END IF;
    IF NEW.assignee_subject IS NULL AND OLD.assignee_subject IS NULL THEN RETURN NEW; END IF;
  END IF;
  SELECT c.workspace_id INTO wid FROM public.evo_projects p
    JOIN public.evo_companies c ON c.id=p.company_id WHERE p.id=NEW.project_id;
  IF NOT coalesce(autonomous_os_internal.can_manage_workspace(wid),false) THEN
    RAISE EXCEPTION 'Only workspace owner may change task assignment' USING ERRCODE='42501';
  END IF;
  IF NEW.assignee_subject IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM public.evo_projects p
    JOIN public.evo_memberships m ON m.workspace_id=wid AND m.subject=NEW.assignee_subject
    WHERE p.id=NEW.project_id AND (
      m.role='owner' OR (m.role='editor' AND (
        EXISTS (SELECT 1 FROM public.evo_company_memberships cm
                WHERE cm.company_id=p.company_id AND cm.subject=m.subject AND cm.role='editor')
        OR EXISTS (SELECT 1 FROM public.evo_project_memberships pm
                   WHERE pm.project_id=p.id AND pm.subject=m.subject AND pm.role='editor')
      ))
    )
  ) THEN
    RAISE EXCEPTION 'Assignee must have project write access' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $assignment$;
REVOKE ALL ON FUNCTION autonomous_os_internal.validate_task_assignment() FROM PUBLIC;
DROP TRIGGER IF EXISTS evo_validate_task_assignment ON public.evo_tasks;
CREATE TRIGGER evo_validate_task_assignment BEFORE INSERT OR UPDATE OF assignee_subject, project_id
  ON public.evo_tasks FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.validate_task_assignment();

-- Task priorities are independent of project priority. Existing rows default
-- to normal, and PostgreSQL rejects unknown values independently of FastAPI.
ALTER TABLE public.evo_tasks ADD COLUMN IF NOT EXISTS priority varchar(20) NOT NULL DEFAULT 'normal';
DO $task_priority$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
    WHERE conrelid='public.evo_tasks'::regclass AND conname='evo_task_priority_check') THEN
    ALTER TABLE public.evo_tasks ADD CONSTRAINT evo_task_priority_check
      CHECK (priority IN ('low','normal','high','critical'));
  END IF;
END $task_priority$;

-- Reversible archive state is distinct from completion and from ACL.
ALTER TABLE public.evo_projects ADD COLUMN IF NOT EXISTS archived_at timestamptz;
ALTER TABLE public.evo_tasks ADD COLUMN IF NOT EXISTS archived_at timestamptz;

CREATE OR REPLACE FUNCTION autonomous_os_internal.validate_archive_change()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $archive$
DECLARE wid uuid;
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.archived_at IS NULL THEN RETURN NEW; END IF;
  ELSE
    IF NEW.archived_at IS NOT DISTINCT FROM OLD.archived_at THEN RETURN NEW; END IF;
  END IF;
  IF TG_TABLE_NAME='evo_projects' THEN
    SELECT c.workspace_id INTO wid FROM public.evo_companies c WHERE c.id=NEW.company_id;
  ELSE
    SELECT c.workspace_id INTO wid FROM public.evo_projects p
      JOIN public.evo_companies c ON c.id=p.company_id WHERE p.id=NEW.project_id;
  END IF;
  IF NOT coalesce(autonomous_os_internal.can_manage_workspace(wid),false) THEN
    RAISE EXCEPTION 'Only workspace owner may archive or restore' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $archive$;
REVOKE ALL ON FUNCTION autonomous_os_internal.validate_archive_change() FROM PUBLIC;
DROP TRIGGER IF EXISTS evo_validate_project_archive ON public.evo_projects;
CREATE TRIGGER evo_validate_project_archive BEFORE INSERT OR UPDATE OF archived_at ON public.evo_projects
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.validate_archive_change();
DROP TRIGGER IF EXISTS evo_validate_task_archive ON public.evo_tasks;
CREATE TRIGGER evo_validate_task_archive BEFORE INSERT OR UPDATE OF archived_at ON public.evo_tasks
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.validate_archive_change();

-- Reviewed lessons are immutable; reviewers cannot be impersonated.
CREATE OR REPLACE FUNCTION autonomous_os_internal.validate_lesson_review()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $lesson$
DECLARE wid uuid;
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.status <> 'draft' OR NEW.reviewed_by <> '' OR NEW.reviewed_at IS NOT NULL THEN
      RAISE EXCEPTION 'Lessons must start as drafts' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status <> 'draft' THEN
    RAISE EXCEPTION 'Reviewed lessons are immutable' USING ERRCODE='42501';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  IF NEW.department_id IS DISTINCT FROM OLD.department_id THEN
    RAISE EXCEPTION 'Lesson department is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.status='draft' THEN
    IF NEW.reviewed_by <> '' OR NEW.reviewed_at IS NOT NULL THEN
      RAISE EXCEPTION 'Draft cannot carry review attestation' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  SELECT c.workspace_id INTO wid FROM public.evo_departments d
    JOIN public.evo_companies c ON c.id=d.company_id WHERE d.id=NEW.department_id;
  IF NOT coalesce(autonomous_os_internal.can_manage_workspace(wid),false)
    OR NEW.reviewed_by IS DISTINCT FROM current_setting('app.subject',true)
    OR NEW.reviewed_at IS NULL THEN
    RAISE EXCEPTION 'Only authenticated owner can review lessons' USING ERRCODE='42501';
  END IF;
  IF NEW.status='approved' AND NEW.evidence_url !~ '^https://[^[:space:]]+' THEN
    RAISE EXCEPTION 'Approval requires HTTPS evidence' USING ERRCODE='23514';
  END IF;
  IF (NEW.title,NEW.category,NEW.situation,NEW.outcome,NEW.learning,NEW.observed_at)
    IS DISTINCT FROM (OLD.title,OLD.category,OLD.situation,OLD.outcome,OLD.learning,OLD.observed_at) THEN
    RAISE EXCEPTION 'Review cannot rewrite lesson content' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $lesson$;
REVOKE ALL ON FUNCTION autonomous_os_internal.validate_lesson_review() FROM PUBLIC;
DROP TRIGGER IF EXISTS evo_validate_lesson_review ON public.evo_department_lessons;
CREATE TRIGGER evo_validate_lesson_review BEFORE INSERT OR UPDATE OR DELETE ON public.evo_department_lessons
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.validate_lesson_review();

-- An approved commercial record and its lines cannot be rewritten.
CREATE OR REPLACE FUNCTION autonomous_os_internal.guard_quote()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $quote$
DECLARE wid uuid;
BEGIN
  IF TG_OP='INSERT' THEN
    IF NEW.status='approved' THEN
      RAISE EXCEPTION 'Quote must start unapproved' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status='approved' THEN
    RAISE EXCEPTION 'Approved quote is immutable' USING ERRCODE='42501';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  IF NEW.company_id IS DISTINCT FROM OLD.company_id THEN
    RAISE EXCEPTION 'Quote company is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.status='approved' THEN
    SELECT workspace_id INTO wid FROM public.evo_companies WHERE id=NEW.company_id;
    IF NOT coalesce(autonomous_os_internal.can_manage_workspace(wid),false)
      OR OLD.status <> 'draft' OR NEW.revision <> OLD.revision+1
      OR (to_jsonb(NEW)-'status'-'revision'-'updated_at') IS DISTINCT FROM
         (to_jsonb(OLD)-'status'-'revision'-'updated_at') THEN
      RAISE EXCEPTION 'Invalid approval transition' USING ERRCODE='42501';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM public.evo_proposal_line_items WHERE proposal_id=NEW.id) THEN
      RAISE EXCEPTION 'Approval requires line items' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $quote$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.guard_quote_line()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $line$
DECLARE pid uuid; quote_status text;
BEGIN
  IF TG_OP='UPDATE' AND NEW.proposal_id IS DISTINCT FROM OLD.proposal_id THEN
    RAISE EXCEPTION 'Line cannot move between quotes' USING ERRCODE='42501';
  END IF;
  IF TG_OP='DELETE' THEN pid:=OLD.proposal_id; ELSE pid:=NEW.proposal_id; END IF;
  SELECT status INTO quote_status FROM public.evo_proposals WHERE id=pid FOR UPDATE;
  IF quote_status='approved' THEN
    RAISE EXCEPTION 'Approved quote lines are immutable' USING ERRCODE='42501';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $line$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.guard_quote_snapshot()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $snapshot$
DECLARE q public.evo_proposals%ROWTYPE; wid uuid; lines jsonb; subtotal numeric; tax numeric;
BEGIN
  SELECT * INTO q FROM public.evo_proposals WHERE id=NEW.proposal_id FOR UPDATE;
  SELECT workspace_id INTO wid FROM public.evo_companies WHERE id=q.company_id;
  IF NOT coalesce(autonomous_os_internal.can_manage_workspace(wid),false)
    OR NEW.approved_by IS DISTINCT FROM current_setting('app.subject',true)
    OR q.status IS DISTINCT FROM 'approved' OR NEW.revision IS DISTINCT FROM q.revision-1
    OR NEW.snapshot->>'quote_id' IS DISTINCT FROM q.id::text
    OR NEW.snapshot->>'revision' IS DISTINCT FROM NEW.revision::text
    OR NOT coalesce(NEW.snapshot->>'evidence_url' ~ '^https://[^[:space:]]+$',false)
    OR NOT coalesce(length(btrim(NEW.snapshot->>'summary')) BETWEEN 1 AND 20000,false)
    OR NOT coalesce(length(NEW.snapshot->>'evidence_url') BETWEEN 8 AND 2048,false) THEN
    RAISE EXCEPTION 'Invalid approval snapshot provenance' USING ERRCODE='42501';
  END IF;
  -- Capture the authoritative persisted data, not the request's financial fields.
  -- The parent row is locked; line writers take the same lock.
  SELECT coalesce(jsonb_agg(to_jsonb(i) || jsonb_build_object(
      'quantity',i.quantity::text,'unit_price',i.unit_price::text)
      ORDER BY i.item_order,i.id),'[]'::jsonb),
    coalesce(sum(i.quantity*i.unit_price),0)
    INTO lines,subtotal FROM public.evo_proposal_line_items i WHERE i.proposal_id=q.id;
  IF jsonb_array_length(lines)=0 THEN
    RAISE EXCEPTION 'Approval requires line items' USING ERRCODE='23514';
  END IF;
  tax:=subtotal*q.tax_percent/100;
  NEW.approved_at:=statement_timestamp();
  NEW.snapshot:=jsonb_build_object(
    'quote_id',q.id,'revision',NEW.revision,
    'evidence_url',NEW.snapshot->>'evidence_url','summary',NEW.snapshot->>'summary',
    'quote',to_jsonb(q)||jsonb_build_object(
      'tax_percent',q.tax_percent::text,'deposit_percent',q.deposit_percent::text,
      'subtotal',subtotal::text,'tax_amount',tax::text,'total',(subtotal+tax)::text),
    'items',lines
  );
  RETURN NEW;
END $snapshot$;

CREATE OR REPLACE FUNCTION autonomous_os_internal.require_quote_snapshot()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $required$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM public.evo_proposal_approval_snapshots s
    WHERE s.proposal_id=NEW.id AND s.revision=NEW.revision-1) THEN
    RAISE EXCEPTION 'Approved quote requires snapshot in same transaction' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $required$;

REVOKE ALL ON FUNCTION autonomous_os_internal.guard_quote(), autonomous_os_internal.guard_quote_line(),
  autonomous_os_internal.guard_quote_snapshot(), autonomous_os_internal.require_quote_snapshot() FROM PUBLIC;
DROP TRIGGER IF EXISTS evo_guard_quote ON public.evo_proposals;
CREATE TRIGGER evo_guard_quote BEFORE INSERT OR UPDATE OR DELETE ON public.evo_proposals
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.guard_quote();
DROP TRIGGER IF EXISTS evo_guard_quote_line ON public.evo_proposal_line_items;
CREATE TRIGGER evo_guard_quote_line BEFORE INSERT OR UPDATE OR DELETE ON public.evo_proposal_line_items
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.guard_quote_line();
DROP TRIGGER IF EXISTS evo_guard_quote_snapshot ON public.evo_proposal_approval_snapshots;
CREATE TRIGGER evo_guard_quote_snapshot BEFORE INSERT ON public.evo_proposal_approval_snapshots
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.guard_quote_snapshot();
DROP TRIGGER IF EXISTS evo_require_quote_snapshot ON public.evo_proposals;
CREATE CONSTRAINT TRIGGER evo_require_quote_snapshot AFTER UPDATE ON public.evo_proposals
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.status='approved')
  EXECUTE FUNCTION autonomous_os_internal.require_quote_snapshot();

-- Prevent project-level grants from being used to move records into
-- companies/projects that the member was never authorized to administer.
CREATE OR REPLACE FUNCTION autonomous_os_internal.guard_project_relationship()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $project_link$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id OR NEW.company_id IS DISTINCT FROM OLD.company_id THEN
    RAISE EXCEPTION 'Project identity and company are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.client_id IS DISTINCT FROM OLD.client_id THEN
    -- FK cleanup may clear a reference during a trusted cascading delete.
    IF NOT coalesce(autonomous_os_internal.can_company(OLD.company_id,true),false)
       AND NOT (NEW.client_id IS NULL AND pg_trigger_depth()>1) THEN
      RAISE EXCEPTION 'Client link requires company write access' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $project_link$;
CREATE OR REPLACE FUNCTION autonomous_os_internal.guard_task_relationship()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $task_link$
BEGIN
  IF NEW.id IS DISTINCT FROM OLD.id OR NEW.project_id IS DISTINCT FROM OLD.project_id THEN
    RAISE EXCEPTION 'Task identity and project are immutable' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $task_link$;
REVOKE ALL ON FUNCTION autonomous_os_internal.guard_project_relationship(),
  autonomous_os_internal.guard_task_relationship() FROM PUBLIC;
DROP TRIGGER IF EXISTS evo_guard_project_relationship ON public.evo_projects;
CREATE TRIGGER evo_guard_project_relationship BEFORE UPDATE ON public.evo_projects
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.guard_project_relationship();
DROP TRIGGER IF EXISTS evo_guard_task_relationship ON public.evo_tasks;
CREATE TRIGGER evo_guard_task_relationship BEFORE UPDATE ON public.evo_tasks
  FOR EACH ROW EXECUTE FUNCTION autonomous_os_internal.guard_task_relationship();

COMMIT;
