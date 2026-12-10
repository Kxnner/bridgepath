// Run on the corrected case. The old fact is closed and only the new document is held.
MATCH (c:Case {caseId: $case})-[:HAS_FACT]->(current:Fact)
      -[:SUPERSEDES]->(previous:Fact)<-[:HAS_FACT]-(c)
RETURN c.caseId AS caseId, previous.documentTypeId AS oldDocument,
       previous.closedAt IS NOT NULL AS oldFactClosed,
       current.documentTypeId AS newDocument, current.closedAt IS NULL AS newFactActive,
       [(c)-[:HOLDS]->(d:DocumentType) | d.id] AS held
