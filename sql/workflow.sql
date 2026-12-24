-- Owner: Bereket. Run after schema.sql.

-- Before an update: protect resolved cases, record who resolved and when
CREATE OR REPLACE FUNCTION check_review_case()
RETURNS trigger AS $$
BEGIN
    IF OLD.status = 'resolved' THEN
        RAISE EXCEPTION 'This case is already resolved';
    END IF;

    IF NEW.status = 'resolved' THEN
        NEW.resolved_by := session_user;
        NEW.resolved_at := now();
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_check_case ON review_case;
CREATE TRIGGER trg_check_case
BEFORE UPDATE ON review_case
FOR EACH ROW EXECUTE FUNCTION check_review_case();

-- After a case is opened or resolved: write the audit row
CREATE OR REPLACE FUNCTION audit_review_case()
RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO review_audit (case_id, action, new_status, reviewer)
        VALUES (NEW.case_id, 'opened', NEW.status, session_user);
    ELSIF NEW.status = 'resolved' THEN
        INSERT INTO review_audit
            (case_id, action, old_status, new_status, decision, reviewer)
        VALUES
            (NEW.case_id, 'resolved', OLD.status, NEW.status,
             NEW.decision, session_user);
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

DROP TRIGGER IF EXISTS trg_audit_case ON review_case;
CREATE TRIGGER trg_audit_case
AFTER INSERT OR UPDATE ON review_case
FOR EACH ROW EXECUTE FUNCTION audit_review_case();