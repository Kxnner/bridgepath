// Trace the active document to the benefit route and its responsible office.
MATCH (c:Case {caseId: $case})-[:HOLDS]->(d:DocumentType)
      <-[:INCLUDES]-(:EvidenceTypeList)<-[:ACCEPTS]-(r:Requirement)
      <-[:HAS_REQUIREMENT]-(s:Service)-[:ACHIEVES]->(g:Goal)<-[:HAS_GOAL]-(c)
MATCH (s)-[:HANDLED_BY]->(office:Authority)
RETURN DISTINCT d.id AS held, g.id AS goal, s.id AS route, r.id AS requirement,
       office.id AS office
ORDER BY route, requirement
