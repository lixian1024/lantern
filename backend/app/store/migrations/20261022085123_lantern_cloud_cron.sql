-- Administrator migration. Vault values are provisioned separately, never in Git.
CREATE EXTENSION IF NOT EXISTS pg_cron WITH SCHEMA pg_catalog;
CREATE EXTENSION IF NOT EXISTS pg_net WITH SCHEMA extensions;

SELECT cron.schedule('lantern-collect', '* * * * *', $job$
  SELECT net.http_post(
    url := (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'lantern_cron_url')
           || '/api/internal/poll?job=' || job_name,
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'Authorization', 'Bearer ' || (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'lantern_cron_secret'),
      'x-vercel-protection-bypass', (SELECT decrypted_secret FROM vault.decrypted_secrets WHERE name = 'lantern_vercel_bypass')
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 290000
  )
  FROM unnest(ARRAY['quotes','cls','em_global','finnhub_news','cninfo',
                   'company_news','edgar','rss','enrich','calendar','postmarket','research']) AS jobs(job_name)
  WHERE NOT EXISTS (
    SELECT 1 FROM lantern.kv
    WHERE key = 'scheduler:lease:' || job_name
      AND expires_at > (extract(epoch FROM now()) * 1000)::bigint
  );
$job$);

-- Enable after the production endpoint and Vault secrets have been verified.
SELECT cron.alter_job(jobid, active := false) FROM cron.job WHERE jobname = 'lantern-collect';
