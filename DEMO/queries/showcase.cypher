// Showcase queries for the whole-corpus graphs: corpus-final (991 minisites) and
// corpus-v3-01, the first full run, which the Aura copy holds.
//
// Written on corpus-v3-01's Aura copy (Query or Browser) and checked on corpus-final on
// 2026-11-27: all but #15 and #25-#27, which need APOC, also run on a local Neo4j. The
// numbers in the comments are corpus-v3-01's; corpus-final's are close (Pedro Aguirre Cerda:
// 125 statements in the same 43 minisites). Every query is anchored on an entity, a
// predicate or a year, or aggregates: none renders the whole graph. Times measured on Aura
// Free: 0.1-3 s; on a local corpus-final, under 1 s.
//
// Before a demo:
// - Resume the Aura instance a day early: a paused instance does not resolve in DNS.
// - Captions, set once from the result legend (click a label or a relationship type):
//     Entity -> canonical_name    Statement -> predicate    Predicate -> label
//     Source -> title             ARG -> role
//   With ARG captioned by role, a Statement reads as the sentence's structure.
//
// Schema reminder:
//   (Statement)-[:ARG {role, order}]->(Entity)    role: sujeto, objeto, atributo, or the
//   (Statement)-[:HAS_PREDICATE]->(Predicate)           preposition (en, de, a, por, ...)
//   (Statement)-[:FROM]->(Source)
//   (Entity)-[:MENTIONED_IN {name, route, score, reason, ...}]->(Source)
//   Statement: predicate (normalized as written), compact, sentence, time_value,
//              time_start/time_end (dates), doc_part (presentacion | cronologia),
//              literal_roles/literal_values
//   Predicate: label (canonical), members (the normalized forms it gathers)
//   Entity:    canonical_name, type, aliases
//
// Each query is preceded by a line '// === <title>' (scripts split the file on it).


// ---------------------------------------------------------------------------------------
// The tour: from one sentence to the whole corpus, and back to the sentence
// ---------------------------------------------------------------------------------------

// === 1. What the graph is made of  [graph]
CALL db.schema.visualization()

// === 2. How big it is  [table]
MATCH (n)
RETURN labels(n)[0] AS label, count(*) AS nodes
ORDER BY nodes DESC

// === 3. One fact is one node, with any number of participants  [graph]
// «El Presidente Salvador Allende nombra al general Augusto Pinochet como nuevo comandante
// en jefe del Ejército»: two minisites state it (two Statement nodes, one per sentence),
// both on the same entities. Click a Statement to read its sentence.
// Pinochet is found by an alias, since the graphs name him differently.
MATCH (pinochet:Entity {type: 'PERSON'}) WHERE 'Augusto Pinochet' IN pinochet.aliases
MATCH (:Entity {canonical_name: 'Salvador Allende Gossens'})<-[:ARG {role: 'sujeto'}]-(st:Statement)
      -[:ARG {role: 'objeto'}]->(pinochet)
MATCH p = (st)-[:ARG|HAS_PREDICATE|FROM]->()
RETURN p

// === 4. A life assembled from 43 minisites  [table]
// 110 statements about Pedro Aguirre Cerda, read in 43 different minisites (his own,
// Gabriela Mistral's, the Frente Popular's, ...), with his role in each.
MATCH (e:Entity {canonical_name: 'Pedro Aguirre Cerda'})<-[a:ARG]-(st:Statement)-[:FROM]->(s:Source)
RETURN st.time_value AS time, a.role AS role, st.compact AS statement, s.title AS minisite
ORDER BY st.time_start

// === 5. The same life as a graph  [graph]
MATCH (:Entity {canonical_name: 'Pedro Aguirre Cerda'})<-[:ARG]-(st:Statement)
WHERE st.time_start IS NOT NULL
WITH st ORDER BY st.time_start LIMIT 40
MATCH p = (st)-[:ARG]->(:Entity)
RETURN p

// === 6. Two people: everything the corpus says about them together  [graph]
// He named her teacher in Punta Arenas (1918), she was named in Los Andes at his request
// (1919), she wrote to him (1926), he named her envoy to Central America (1939).
MATCH (:Entity {canonical_name: 'Gabriela Mistral', type: 'PERSON'})<-[:ARG]-(st:Statement)
      -[:ARG]->(:Entity {canonical_name: 'Pedro Aguirre Cerda'})
MATCH p = (st)-[:ARG|FROM]->()
RETURN p

// === 6b. ... and as a table, with the sentences
MATCH (:Entity {canonical_name: 'Gabriela Mistral', type: 'PERSON'})<-[:ARG]-(st:Statement)
      -[:ARG]->(:Entity {canonical_name: 'Pedro Aguirre Cerda'})
MATCH (st)-[:FROM]->(s:Source)
RETURN st.time_value AS time, st.compact AS statement, st.sentence AS sentence, s.title AS minisite
ORDER BY st.time_start

// === 7. From Diego Portales to Víctor Jara, through people only  [graph]
// Each hop is a statement; the path crosses minisites no editor linked.
// Other pairs: 'Bernardo O´Higgins' / 'Violeta Parra' (4 hops), 'Pedro de Valdivia' /
// 'Gabriela Mistral' (3).
MATCH (a:Entity {canonical_name: 'Diego Portales', type: 'PERSON'}),
      (b:Entity {canonical_name: 'Víctor Jara', type: 'PERSON'})
MATCH p = shortestPath((a)-[:ARG*..12]-(b))
WHERE all(n IN nodes(p) WHERE n:Statement OR n.type = 'PERSON')
RETURN p

// === 8. Asking by role: who appointed whom to what  [table]
// One canonical predicate gathers «nombrar», «designar» and their variants: 677
// appointments of a person, 124 naming who made them.
MATCH (st:Statement)-[:HAS_PREDICATE]->(:Predicate {label: 'designar'})
MATCH (st)-[:ARG {role: 'objeto'}]->(whom:Entity {type: 'PERSON'})
MATCH (st)-[:ARG {role: 'sujeto'}]->(who:Entity)
OPTIONAL MATCH (st)-[r:ARG]->(post:Entity) WHERE r.role IN ['atributo', 'como']
WITH st, who, whom, post, coalesce(st.literal_roles, []) AS lr, coalesce(st.literal_values, []) AS lv
RETURN st.time_value AS time, who.canonical_name AS appointer, whom.canonical_name AS appointed,
       coalesce(post.canonical_name,
                head([i IN range(0, size(lr) - 1) WHERE lr[i] IN ['atributo', 'como'] | lv[i]])) AS post
ORDER BY st.time_start

// === 9. Asking by a preposition's role: who studied at the Instituto Nacional  [table]
// The place of study is the «en» (or «de») argument of the statement, not a predicate
// "studied_at".
MATCH (st:Statement)-[r:ARG]->(:Entity {canonical_name: 'Instituto Nacional'})
WHERE r.role IN ['en', 'de']
MATCH (st)-[:HAS_PREDICATE]->(p:Predicate)
WHERE p.label IN ['estudiar', 'cursar', 'ingresar', 'educarse', 'egresar', 'formarse']
MATCH (st)-[:ARG {role: 'sujeto'}]->(who:Entity {type: 'PERSON'})
MATCH (st)-[:FROM]->(s:Source)
RETURN who.canonical_name AS person, st.predicate AS predicate, st.time_value AS time, s.title AS minisite
ORDER BY st.time_start

// === 10. The presidents of Chile, read off the corpus  [table]
// No minisite lists them: each row joins the statements of several. 1826-2010.
MATCH (st:Statement)
WHERE st.predicate IN ['asumir', 'asumir como', 'ser elegido', 'elegir', 'convertirse en']
MATCH (st)-[:ARG {role: CASE WHEN st.predicate = 'elegir' THEN 'objeto' ELSE 'sujeto' END}]->(who:Entity {type: 'PERSON'})
OPTIONAL MATCH (st)-[r:ARG]->(post:Entity)
  WHERE r.role IN ['objeto', 'atributo', 'como', 'en', 'a']
    AND post.canonical_name =~ '(?i).*presiden.*rep[uú]blica.*'
WITH st, who, post, coalesce(st.literal_roles, []) AS lr, coalesce(st.literal_values, []) AS lv
WHERE post IS NOT NULL
   OR any(i IN range(0, size(lr) - 1)
          WHERE lr[i] IN ['objeto', 'atributo', 'como', 'en', 'a']
            AND lv[i] =~ '(?i).*presiden.*rep[uú]blica.*')
RETURN st.time_start.year AS year, who.canonical_name AS president,
       count(DISTINCT st.doc_id) AS texts
ORDER BY year

// === 11. Where the sources disagree  [table]
// One-time events (birth, death, founding) dated differently in different texts. Some are
// real disagreements of the site (Pedro Lemebel: 1952 in his minisite, 1955 in «Cronistas
// del siglo XX»), some are homonyms joined by name (the «El Mercurio» of 1827 and of 1900),
// a few are extraction errors. Every row leads back to its sentences (#12).
MATCH (st:Statement)-[:HAS_PREDICATE]->(p:Predicate)
WHERE p.label IN ['nacer', 'morir', 'fundar'] AND st.time_precision IN ['year', 'month', 'day']
MATCH (st)-[:ARG {role: CASE p.label WHEN 'fundar' THEN 'objeto' ELSE 'sujeto' END}]->(e:Entity)
WITH p.label AS event, e, collect(DISTINCT st.time_start.year) AS years,
     collect(DISTINCT st.doc_id) AS texts
WHERE size(years) > 1 AND size(texts) > 1
RETURN event, e.canonical_name AS entity, e.type AS type, years, size(texts) AS texts
ORDER BY texts DESC

// === 12. ... back to the sentences: Pedro Lemebel's birth  [table]
MATCH (:Predicate {label: 'nacer'})<-[:HAS_PREDICATE]-(st:Statement)
      -[:ARG {role: 'sujeto'}]->(:Entity {canonical_name: 'Pedro Lemebel'})
MATCH (st)-[:FROM]->(s:Source)
RETURN st.time_value AS time, st.doc_part AS part, s.title AS minisite, s.url AS url,
       st.sentence AS sentence

// === 13. Why is this the same person? Every identity decision is recorded  [table]
// Names as written in each minisite, the entity they were joined to, and the judge's
// reason ("Carlos Ibáñez del Canpo" is a misspelling; "Rosa Ester Rodríguez Velasco",
// Jorge Alessandri's mother, is Arturo Alessandri's wife).
MATCH (e:Entity)-[m:MENTIONED_IN {route: 'judge:match'}]->(s:Source)
WHERE m.name <> e.canonical_name AND e.type = 'PERSON'
RETURN m.name AS written, e.canonical_name AS entity, round(m.score, 2) AS similarity,
       m.reason AS reason, s.title AS minisite
LIMIT 50

// === 14. ... and similarity alone never merges  [table]
// Candidates almost identical by embedding that the judge kept apart: Manuel José
// Balmaceda (0.97) is the president's father, not the president.
MATCH (e:Entity)-[m:MENTIONED_IN {route: 'judge:new'}]->(s:Source)
WHERE m.score > 0.95
RETURN m.name AS written, m.candidate AS rejected_candidate, round(m.score, 3) AS similarity,
       m.reason AS reason, s.title AS minisite
ORDER BY similarity DESC
LIMIT 30

// === 15. The triple view is a projection of the statement graph  [graph, Aura only: APOC]
// Each statement drawn as sujeto -[PREDICATE_ROLE]-> other participant, as virtual
// relationships (nothing is written). Only 62 of Aguirre Cerda's 110 statements survive:
// the others have no entity subject or a single participant. A triple graph would lose
// them; this one keeps them and can still draw the simple view.
MATCH (:Entity {canonical_name: 'Pedro Aguirre Cerda'})<-[:ARG]-(st:Statement)
MATCH (st)-[:ARG {role: 'sujeto'}]->(subj:Entity)
MATCH (st)-[o:ARG]->(other:Entity) WHERE o.role <> 'sujeto'
RETURN subj, other,
       apoc.create.vRelationship(subj,
         toUpper(replace(st.predicate, ' ', '_'))
           + CASE o.role WHEN 'objeto' THEN '' ELSE '_' + toUpper(replace(o.role, ' ', '_')) END,
         {sentence: st.sentence, time: st.time_value}, other) AS rel


// ---------------------------------------------------------------------------------------
// More
// ---------------------------------------------------------------------------------------

// === 16. Find an entity by any of its names  [table]
MATCH (e:Entity)
WHERE any(a IN e.aliases WHERE toLower(a) CONTAINS toLower('aguirre cerda'))
RETURN e.canonical_name AS entity, e.type AS type, e.aliases AS aliases,
       COUNT { (e)<-[:ARG]-() } AS statements
ORDER BY statements DESC

// === 17. One canonical predicate, its wordings  [table]
MATCH (:Predicate {label: 'designar'})<-[:HAS_PREDICATE]-(st:Statement)
RETURN st.predicate AS normalized_as_written, count(*) AS statements
ORDER BY statements DESC

// === 18. A year: Balmaceda in 1891  [table]
MATCH (st:Statement)-[:ARG]->(:Entity {canonical_name: 'José Manuel Balmaceda'})
WHERE st.time_start >= date('1891-01-01') AND st.time_end <= date('1891-12-31')
MATCH (st)-[:FROM]->(s:Source)
RETURN st.time_value AS time, st.compact AS statement, s.title AS minisite
ORDER BY st.time_start

// === 19. Neruda's books by year of publication  [table]
MATCH (:Entity {canonical_name: 'Pablo Neruda', type: 'PERSON'})<-[:ARG {role: 'sujeto'}]-(st:Statement)
      -[:HAS_PREDICATE]->(:Predicate {label: 'publicar'})
MATCH (st)-[:ARG {role: 'objeto'}]->(w:Entity {type: 'WORK'})
RETURN st.time_start.year AS year, collect(DISTINCT w.canonical_name) AS works
ORDER BY year

// === 20. The entities that tie the corpus together  [table]
MATCH (e:Entity)-[:MENTIONED_IN]->(s:Source)
WITH e, count(DISTINCT s) AS minisites
RETURN e.canonical_name AS entity, e.type AS type, minisites
ORDER BY minisites DESC
LIMIT 30

// === 21. The people most stated about  [table]
MATCH (e:Entity {type: 'PERSON'})<-[:ARG]-(st:Statement)
RETURN e.canonical_name AS person, count(DISTINCT st) AS statements,
       count(DISTINCT st.doc_id) AS texts
ORDER BY statements DESC
LIMIT 30

// === 22. Minisites that talk about the same people  [table]
MATCH (s1:Source)<-[:MENTIONED_IN]-(e:Entity {type: 'PERSON'})-[:MENTIONED_IN]->(s2:Source)
WHERE s1.article_id < s2.article_id
WITH s1, s2, count(DISTINCT e) AS shared, collect(DISTINCT e.canonical_name)[..6] AS some
RETURN s1.title AS minisite, s2.title AS other, shared, some
ORDER BY shared DESC
LIMIT 20

// === 23. Facts stated more than once  [table]
// Statements with the same canonical predicate and the same entities: how many are
// stated in two or more texts, and how many of those disagree on their time: two of their
// intervals, from different texts, do not overlap. Comparing intervals and not start years
// keeps a period ("worked there 1920-1925") from disagreeing with a year inside it.
// Repeated events such as travels count here too; #11 restricts to one-time events.
MATCH (st:Statement)-[:HAS_PREDICATE]->(p:Predicate)
MATCH (st)-[:ARG]->(e:Entity)
WITH st, p, e ORDER BY e.key
WITH st, p, collect(DISTINCT e.key) AS ents
WITH p.key + '|' + reduce(s = '', k IN ents | s + k + ',') AS fact, collect(st) AS sts
WHERE size(sts) > 1
WITH sts,
     size(reduce(acc = [], s IN sts | CASE WHEN s.doc_id IN acc THEN acc ELSE acc + s.doc_id END)) AS texts,
     [s IN sts WHERE s.time_start IS NOT NULL] AS dated
RETURN count(*) AS stated_more_than_once,
       sum(CASE WHEN texts > 1 THEN 1 ELSE 0 END) AS in_two_or_more_texts,
       sum(CASE WHEN texts > 1 AND any(a IN dated WHERE any(b IN dated WHERE
                 a.doc_id <> b.doc_id AND coalesce(a.time_end, a.time_start) < b.time_start))
           THEN 1 ELSE 0 END) AS times_disagree

// === 24. Statements per century  [table; a bar chart in Aura Dashboards]
MATCH (st:Statement) WHERE st.time_start IS NOT NULL
RETURN st.time_start.year / 100 + 1 AS century, count(*) AS statements
ORDER BY century


// ---------------------------------------------------------------------------------------
// The whole graph, in views that can be drawn (Aura only: APOC)
// ---------------------------------------------------------------------------------------

// === 25. Everything in one picture  [graph]
// One virtual node per label (and per entity type), carrying how many nodes it stands
// for; one virtual relationship per type between them, carrying how many it stands for.
// All 68,811 nodes and 212,649 relationships, summarized. Caption nodes by `count`.
CALL apoc.nodes.group(['*'], ['type'])
YIELD nodes, relationships
RETURN nodes, relationships

// === 26. The map of the minisites  [graph]
// Each minisite a node; two are linked when they share at least 6 entities (places left
// out: Santiago alone would link half the corpus). 483 minisites, 823 links; clusters
// appear by period and subject. Lower the 6 for a denser map (5: 614 and 1,550).
MATCH (s1:Source)<-[:MENTIONED_IN]-(e:Entity)-[:MENTIONED_IN]->(s2:Source)
WHERE s1.article_id < s2.article_id AND e.type <> 'PLACE'
WITH s1, s2, count(DISTINCT e) AS shared
WHERE shared >= 6
RETURN s1, s2, apoc.create.vRelationship(s1, 'SHARES', {entities: shared}, s2) AS rel

// === 27. Facts stated in several texts whose years disagree  [graph]
// #23 as a picture. One virtual Fact node per group of statements with the same canonical
// predicate and the same entities, linked to those entities; it carries the predicate,
// how many statements and texts state it, the years they give and their sentences
// (click it). About 730 facts. Caption Fact by `predicate`.
// Without `AND size(years) > 1`: all ~3,700 facts stated in two or more texts (~6,500
// nodes), more than Query draws comfortably.
MATCH (st:Statement)-[:HAS_PREDICATE]->(p:Predicate)
MATCH (st)-[:ARG]->(e:Entity)
WITH st, p, e ORDER BY e.key
WITH st, p, collect(DISTINCT e) AS ents
WITH p, ents, collect(st) AS sts
WHERE size(sts) > 1
WITH p, ents, sts,
     size(reduce(acc = [], s IN sts | CASE WHEN s.doc_id IN acc THEN acc ELSE acc + s.doc_id END)) AS texts,
     reduce(acc = [], s IN sts | CASE WHEN s.time_start IS NULL OR s.time_start.year IN acc
                                      THEN acc ELSE acc + s.time_start.year END) AS years
WHERE texts > 1 AND size(years) > 1
WITH ents, apoc.create.vNode(['Fact'], {predicate: p.label, statements: size(sts), texts: texts,
                                        years: years, sentences: [s IN sts | s.sentence]}) AS fact
UNWIND ents AS e
RETURN fact, e, apoc.create.vRelationship(fact, 'ABOUT', {}, e) AS about
