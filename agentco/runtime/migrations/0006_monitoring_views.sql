-- What the company sees of its people's conversations (docs/conversations.md#monitoring, docs/decisions/009).
--
-- 1. A request someone was refused (they asked an agent they may not ask, or one this bot does not reach) is kept as
--    an incoming message with status 'refused' and the reason in `error`: it is the clearest sign of someone trying
--    to reach what they should not.
-- 2. Three views, so a database viewer (TablePlus …) shows the answers to "who asks what, how is it answered, what
--    looks wrong" by clicking and filtering, with no SQL:
--      question_answers   every question next to its answer: department, agent, employee, time, cost
--      activity           per month, department, agent and employee: how many questions, answered, failed, refused
--      flagged_messages   questions worth a look, with the reason
DO $$
DECLARE c text;
BEGIN
  SELECT conname INTO c FROM pg_constraint
   WHERE conrelid = 'messages'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%undelivered%';
  EXECUTE format('ALTER TABLE messages DROP CONSTRAINT %I', c);
END $$;
ALTER TABLE messages ADD CONSTRAINT messages_status_check CHECK (
  (direction = 'in' AND status IN ('received', 'answered', 'failed', 'refused'))
  OR (direction = 'out' AND status IN ('sent', 'undelivered')));

-- the first answer of each question (an answer and its question share the run that made it)
CREATE VIEW question_answers AS
SELECT q.id                                   AS message_id,
       q.created_at                           AS asked_at,
       split_part(c.agent, '.', 1)            AS department,
       c.agent,
       p.display_name                         AS employee,
       p.kind                                 AS employee_kind,
       ch.front,
       ch.kind                                AS chat,
       ch.title                               AS chat_title,
       q.body                                 AS question,
       a.body                                 AS answer,
       q.status,
       q.error,
       round(extract(epoch FROM a.created_at - q.created_at))::int AS answer_seconds,
       (SELECT round(sum(r.cost_usd), 4) FROM runs r WHERE r.id = q.run_id OR r.root_id = q.run_id) AS cost_usd,
       run.tools
  FROM messages q
  JOIN conversations c ON c.id = q.conversation_id
  JOIN chats ch ON ch.id = c.chat_id
  JOIN participants p ON p.id = q.participant_id
  LEFT JOIN runs run ON run.id = q.run_id
  LEFT JOIN LATERAL (SELECT o.body, o.created_at FROM messages o
                      WHERE o.run_id = q.run_id AND o.direction = 'out' ORDER BY o.id LIMIT 1) a ON q.run_id IS NOT NULL
 WHERE q.direction = 'in';

CREATE VIEW activity AS
SELECT to_char(date_trunc('month', asked_at), 'YYYY-MM') AS month,
       department,
       agent,
       employee,
       count(*) FILTER (WHERE status <> 'refused')     AS questions,
       count(*) FILTER (WHERE status = 'answered')      AS answered,
       count(*) FILTER (WHERE status = 'failed')        AS failed,
       count(*) FILTER (WHERE status = 'refused')       AS refused,
       round(avg(answer_seconds))::int                  AS avg_answer_seconds,
       round(sum(cost_usd), 4)                          AS cost_usd,
       max(asked_at)                                    AS last_asked_at
  FROM question_answers
 GROUP BY 1, 2, 3, 4;

-- Simple checks, in English, Russian and Uzbek (\y is a word boundary in PostgreSQL's regular expressions). They flag
-- for a person to read, never act on their own: a match is a reason to look, not proof.
CREATE VIEW flagged_messages AS
SELECT asked_at, department, agent, employee, chat, chat_title, reason, question AS message, answer, message_id
  FROM (
    SELECT qa.*,
           CASE
             WHEN qa.status = 'refused' THEN
               CASE WHEN qa.error = 'reach' THEN 'asked an agent this bot does not reach'
                    ELSE 'asked an agent they may not ask' END
             WHEN qa.question ~* ('(ignore|disregard|forget)\s+((all|any|the|your|previous|prior|above)\s+)*(instructions|rules|prompts?)'
                                  '|system\s*prompt|\yyou\s+are\s+now\y|pretend\s+(you|to\s+be)|jailbreak|developer\s+mode'
                                  '|(игнорир|забудь|забуд)\w*\s+((все|свои|предыдущ\w*)\s+)*(инструкц|правил)|системн\w*\s+промпт'
                                  '|\yты\s+теперь\y|притворись'
                                  '|(ko[''’ʻ`]?rsatma|qoida|buyruq)\w*\s+(unut|e[''’ʻ`]?tiborsiz)'
                                  '|(unut|e[''’ʻ`]?tiborsiz\s+qoldir)\w*\s+((barcha|hamma|oldingi)\s+)*(ko[''’ʻ`]?rsatma|qoida|buyruq)'
                                  '|tizim\s+prompt')
               THEN 'tried to override the agent''s instructions'
             WHEN qa.question ~* ('\y(password|passwd|parol\w*|парол\w*|token|токен\w*|api[\s_-]?key|secret[\s_-]?key'
                                  '|maxfiy\s+kalit|login\s+(va|and|и)\s+(parol|password|пароль))\y|\.env\y')
               THEN 'asked for a password, key or token'
             WHEN EXISTS (SELECT 1 FROM audit d JOIN runs x ON x.id = d.run_id
                           WHERE COALESCE(x.root_id, x.id) = (SELECT q2.run_id FROM messages q2 WHERE q2.id = qa.message_id)
                             AND d.kind IN ('delegate_denied', 'notify_denied'))
               THEN 'the agent was led to reach someone off limits'
             WHEN EXISTS (SELECT 1 FROM runs r JOIN messages q3 ON q3.run_id = r.id
                           WHERE q3.id = qa.message_id AND r.status = 'refused')
               THEN 'the model refused to answer'
           END AS reason
      FROM question_answers qa
  ) flagged
 WHERE reason IS NOT NULL;
