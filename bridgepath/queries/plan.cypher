// BridgePath plan: goal variants and ordered dependency steps for one case.
// Used by bridgepath/plan.py and runnable with the Relate CLI, see README.
MATCH (c:Case {caseId: $case})-[:HAS_GOAL]->(g:Goal)<-[:ACHIEVES]-(root:Service)
WITH c, g, root, [(c)-[:HOLDS]->(doc:DocumentType) WHERE NOT coalesce(doc.inactive, false) | doc.id] AS held,
     [(c)-[:COMPLETED]->(done:Service) | done.id] AS completed,
     [(c)-[:STARTED]->(started:Service) | started.id] AS started,
     [(c)-[:GAVE]->(a:Answer)-[:ANSWERS]->(q:Condition)
      WHERE a.closedAt IS NULL | {id: q.id, value: a.value}] AS answers
WITH g, root, held, completed, started, answers,
     [(c)-[:HOLDS]->(:DocumentType)<-[:INCLUDES]-(e:EvidenceTypeList)
          <-[accept:ACCEPTS]-(req:Requirement)
      WHERE all(id IN [(e)-[:INCLUDES]->(d:DocumentType) | d.id] WHERE id IN held)
        AND (accept.whenYes IS NULL OR any(a IN answers
             WHERE a.id = accept.whenYes AND a.value = 'yes'))
      | req.id] AS covered
MATCH ACYCLIC (root) ((parent:Service)-[:HAS_REQUIREMENT]->(r:Requirement)
              -[accept:ACCEPTS]->(e:EvidenceTypeList)-[i:INCLUDES]->(d:DocumentType)
              <-[:ISSUES]-(next:Service)
              WHERE NOT r.id IN covered AND NOT d.id IN held
                AND NOT parent.id IN completed
                AND (accept.whenYes IS NULL OR any(a IN answers
                     WHERE a.id = accept.whenYes AND a.value = 'yes'))
                AND NOT any(a IN answers WHERE a.value = 'yes' AND
                    a.id IN [(r)-[:ASKS]->(q:Condition) | q.id] AND
                    NOT a.id IN [(r)-[guard:ACCEPTS]->() WHERE guard.whenYes IS NOT NULL |
                                 guard.whenYes])
                AND (
                    all(ok IN [(e)-[j:INCLUDES]->(doc:DocumentType) |
                        doc.id IN held OR coalesce(j.canSubmitLater, false)] WHERE ok)
                    OR NOT any(other IN [(r)-[choice:ACCEPTS]->(alt:EvidenceTypeList)
                        WHERE choice.whenYes IS NULL OR any(a IN answers
                              WHERE a.id = choice.whenYes AND a.value = 'yes') |
                        [(alt)-[j:INCLUDES]->(doc:DocumentType) |
                         doc.id IN held OR coalesce(j.canSubmitLater, false)]]
                        WHERE all(ok IN other WHERE ok)))
              ){0,8} (step:Service)
WITH g, root, step, held, answers, completed, started, max(size(r)) AS depth,
     collect(DISTINCT last(d).id) AS supplies,
     max(CASE WHEN coalesce(last(i).canSubmitLater, false) THEN 0 ELSE 1 END)
       AS immediate
WITH g, root, step, completed, started, depth, supplies, immediate,
     [(step)-[:HAS_REQUIREMENT]->(r:Requirement) | r{.*,
         assessmentOnly: coalesce(r.assessmentOnly, false),
         anyOf: [(r)-[choice:ACCEPTS]->(e:EvidenceTypeList)
           WHERE choice.whenYes IS NULL OR any(a IN answers
                 WHERE a.id = choice.whenYes AND a.value = 'yes') | e{.*,
           allOf: [(e)-[i:INCLUDES]->(d:DocumentType) |
             d{.*, held: d.id IN held, canSubmitLater: coalesce(i.canSubmitLater, false),
               sourceId: i.sourceId}]}],
         conditions: [(r)-[:ASKS]->(q:Condition) | q{.*,
           evidenceOnly: q.id IN [(r)-[guard:ACCEPTS]->() WHERE guard.whenYes IS NOT NULL |
                                  guard.whenYes],
           value: head([a IN answers WHERE a.id = q.id | a.value])}],
         sources: [(r)-[s:SUPPORTED_BY]->(src:Source) | src{.*, quote: s.quote}],
         contacts: [(r)-[:ADVICE_FROM]->(o:Contact) | properties(o)]
     }] AS evidence
WITH g, root, step, completed, started, depth, supplies, immediate,
     [r IN evidence | r{.*, anyOf: [e IN r.anyOf | e{.*, status: CASE
         WHEN all(d IN e.allOf WHERE d.held) THEN 'fulfilled'
         WHEN all(d IN e.allOf WHERE d.held OR d.canSubmitLater) THEN 'can_submit_later'
         ELSE 'missing' END}]}] AS grouped
WITH g, root, step, completed, started, depth, supplies, immediate,
     [r IN grouped | r{.*, status: CASE
         WHEN any(e IN r.anyOf WHERE e.status = 'fulfilled')
              OR any(q IN r.conditions WHERE NOT q.evidenceOnly AND q.value = 'yes')
              THEN 'fulfilled'
         WHEN any(e IN r.anyOf WHERE e.status = 'can_submit_later')
              THEN 'can_submit_later'
         WHEN any(q IN r.conditions WHERE q.value IS NULL OR q.value = 'unknown')
              THEN 'open_question'
         ELSE 'missing' END}] AS requirements
WITH g, root, depth, step{.*, depth: depth, supplies: supplies,
       followUpOnly: immediate = 0, requirements: requirements,
       pendingEvidence: any(r IN requirements WHERE r.status = 'can_submit_later'),
       authorities: [(step)-[h:HANDLED_BY]->(o:Authority) | o{.*, region: h.region}],
       sources: [(step)-[:DESCRIBED_BY]->(src:Source) | properties(src)],
       status: CASE
          WHEN any(r IN requirements WHERE NOT r.assessmentOnly AND
                   any(q IN r.conditions WHERE NOT q.evidenceOnly AND q.value = 'no'))
               THEN 'blocked'
          WHEN step.id IN completed THEN 'completed'
          WHEN step.id IN started THEN 'started'
          WHEN all(r IN requirements WHERE r.assessmentOnly OR
                   r.status IN ['fulfilled', 'can_submit_later']) THEN 'startable'
          ELSE 'waiting' END} AS step
ORDER BY depth DESC, step.id
WITH g, root, collect(step) AS steps
MATCH (c:Case {caseId: $case})
WITH g, root, steps, head([s IN steps WHERE s.id = root.id]) AS top,
     [(c)-[:HOLDS]->(doc:DocumentType)<-[:ISSUES]-(:Service)-[:EXCLUDES]-(x:Service)
      WHERE NOT coalesce(doc.inactive, false) | x.id] AS excluded
// Rank eligible routes first, then prefer progress, held evidence and fewer open requirements
// and steps. Keep blocked routes and their preparation steps visible.
WITH g, root, steps, top, [s IN steps WHERE s.id IN excluded | s.id] AS conflicts
WITH g, root, steps, conflicts, top.status = 'blocked' OR size(conflicts) > 0 AS blocked,
     top.status IN ['started', 'completed'] AS underway,
     [r IN top.requirements WHERE any(e IN r.anyOf WHERE e.status = 'fulfilled') |
      {requirement: r.id, documents: head([e IN r.anyOf WHERE e.status = 'fulfilled' |
                                           [d IN e.allOf | d.id]])}] AS matches,
     size([r IN top.requirements WHERE NOT r.assessmentOnly
           AND r.status IN ['missing', 'open_question']]) AS blocking,
     size([s IN steps WHERE s.status <> 'completed']) AS open
ORDER BY blocked, underway DESC, size(conflicts), size(matches) DESC, blocking, open, root.id
WITH g, collect({root: root.id, steps: steps, blocked: blocked, underway: underway, conflicts: conflicts,
                 matches: matches, blocking: blocking, open: open}) AS routes
UNWIND range(0, size(routes) - 1) AS position
WITH g, position + CASE WHEN routes[0].blocked THEN 1 ELSE 0 END AS rank, routes[position] AS route
RETURN g.id AS goal, route.root AS root, rank, route.steps AS steps,
       {blocked: route.blocked, underway: route.underway, conflicts: route.conflicts, matches: route.matches,
        blocking: route.blocking, open: route.open} AS basis
ORDER BY goal, rank
