-- Q10  What did the pipeline have to correct, and what is still open?
--
-- Every correction the cleaning layer made is recorded on the row it changed,
-- so the flag counts below are an audit trail rather than a summary written by
-- hand.  The rows needing confirmation are the ones a human still has to
-- resolve -- in practice, the daily "ask driver X which trailer he has" list.
WITH truck_flags AS (
    SELECT 'tractor-day' AS entity, 'yard claim rejected' AS issue,
           COUNT(*) AS rows_affected
    FROM fact_truck_day WHERE flags LIKE '%yard_claim_rejected%'
    UNION ALL
    SELECT 'tractor-day', 'no usable position', COUNT(*)
    FROM fact_truck_day WHERE flags LIKE '%no_position%'
),
trailer_flags AS (
    SELECT 'trailer-day', 'absent from both trackers', COUNT(*)
    FROM fact_trailer_day WHERE flags LIKE '%not_tracked%'
    UNION ALL
    SELECT 'trailer-day', 'tracker frozen (reading over 14 days old)', COUNT(*)
    FROM fact_trailer_day WHERE flags LIKE '%tracker_frozen%'
    UNION ALL
    SELECT 'trailer-day', 'yard claim rejected', COUNT(*)
    FROM fact_trailer_day WHERE flags LIKE '%yard_claim_rejected%'
),
assign_flags AS (
    SELECT 'pairing', 'resolved by position', COUNT(*)
    FROM fact_assignment WHERE match_source = 'location'
    UNION ALL
    SELECT 'pairing', 'inferred: continuity', COUNT(*)
    FROM fact_assignment WHERE match_source = 'continuity_fallback'
    UNION ALL
    SELECT 'pairing', 'inferred: elimination', COUNT(*)
    FROM fact_assignment WHERE match_source = 'elimination'
    UNION ALL
    SELECT 'pairing', 'ambiguous cluster (margin too thin)', COUNT(*)
    FROM fact_assignment WHERE flags LIKE '%ambiguous_cluster%'
    UNION ALL
    SELECT 'pairing', 'roster disagrees with position', COUNT(*)
    FROM fact_assignment WHERE flags LIKE '%roster_disagrees%'
    UNION ALL
    SELECT 'pairing', 'NEEDS DRIVER CONFIRMATION', COUNT(*)
    FROM fact_assignment WHERE needs_confirmation = 1
),
invoice_flags AS (
    SELECT 'invoice', 'no unit number on the entry', COUNT(*)
    FROM fact_invoice WHERE flags LIKE '%no_unit_number%'
    UNION ALL
    SELECT 'invoice', 'payer contradicts operating authority', COUNT(*)
    FROM fact_invoice WHERE flags LIKE '%payer_authority_mismatch%'
)
SELECT * FROM truck_flags
UNION ALL SELECT * FROM trailer_flags
UNION ALL SELECT * FROM assign_flags
UNION ALL SELECT * FROM invoice_flags
ORDER BY entity, rows_affected DESC;
