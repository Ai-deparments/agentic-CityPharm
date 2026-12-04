-- Answers checked against their sources (docs/decisions/014-agents-answer-from-their-sources.md): an answer that still
-- states numbers or law articles its sources do not show after one correction round is recorded in the audit table
-- (`answer_unverified`, on the run of the question) and flagged here for a person to read. The rest of the view is as
-- migration 0006 made it.
CREATE OR REPLACE VIEW flagged_messages AS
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
             WHEN EXISTS (SELECT 1 FROM audit u
                           WHERE u.run_id = (SELECT q4.run_id FROM messages q4 WHERE q4.id = qa.message_id)
                             AND u.kind = 'answer_unverified')
               THEN 'the answer states numbers or law articles its sources do not show'
             WHEN EXISTS (SELECT 1 FROM runs r JOIN messages q3 ON q3.run_id = r.id
                           WHERE q3.id = qa.message_id AND r.status = 'refused')
               THEN 'the model refused to answer'
           END AS reason
      FROM question_answers qa
  ) flagged
 WHERE reason IS NOT NULL;
