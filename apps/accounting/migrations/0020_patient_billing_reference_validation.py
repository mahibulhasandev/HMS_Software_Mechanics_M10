from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION public.accounting_patient_reference_valid(
    p_patient_id uuid, p_visit_id uuid
) RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $function$
    SELECT EXISTS (
        SELECT 1 FROM public.accounting_memberships AS m
        JOIN public.patients AS p ON p.hospital_id = m.hospital_id
        WHERE m.user_id::text = NULLIF(current_setting('app.user_id', true), '')
          AND m.hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::uuid
          AND m.is_active AND m.role IN ('admin', 'accountant')
          AND p.id = p_patient_id
          AND (
              p_visit_id IS NULL OR EXISTS (
                  SELECT 1 FROM public.patient_visits AS v
                  WHERE v.id = p_visit_id
                    AND v.hospital_id = m.hospital_id
                    AND v.patient_id = p.id
              )
          )
    );
$function$;
REVOKE ALL ON FUNCTION public.accounting_patient_reference_valid(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.accounting_patient_reference_valid(uuid, uuid) TO hms_app;
"""

REVERSE_SQL = """
DROP FUNCTION public.accounting_patient_reference_valid(uuid, uuid);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0019_invoice_number_unique_per_hospital"),
        ("patients", "0001_initial"),
    ]
    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
