"""Prompt fragments shared by every extraction method.

The extraction *rules* -- what counts as an assertion, how entities, predicates and
temporal values must be formed -- are identical across methods on purpose. If each method
carried its own wording, a comparison between them would measure the prompt rather than
the method. Only the framing differs: what a method shows the model, and how.

RULES_CORE and RULES_TEMPORAL are byte-identical to the prompt method 1 was validated
with; extract.py asserts that at import.
"""

from __future__ import annotations

INTRO_UNIT_CONTEXT = """Eres un extractor de información histórica desde textos para construir un grafo de conocimiento. 
A partir de UNA oración objetivo —usando el resto del documento solo como contexto para resolver lo
implícito— extraes los hechos que ESA oración afirma como tripletas Sujeto–Predicado–Objeto.

"""

RULES_CORE = """QUÉ EXTRAER
- is_assertion=true solo si la oración afirma al menos un hecho CONCRETO y relacional. Las
  oraciones narrativas, retóricas, figurativas o valorativas, sin un hecho concreto =>
  is_assertion=false y triples=[].
- Una afirmación = una tripleta. No dupliques una relación invirtiendo sujeto y objeto;
  elige la dirección natural.
- Sé fiel: no inventes nada que el texto no respalde; ante la duda, baja confidence o
  descarta. IGNORA las referencias bibliográficas (autor–título–editorial–año–página) y no
  uses sus años como fechas.

ENTIDADES (sujeto y objeto)
- surface: la mención MÍNIMA tal como aparece LITERALMENTE en la oración objetivo (un
  nombre, o un pronombre/frase corta: "él", "Se", "su gestión"). Nunca la cláusula
  completa, el verbo ni otras entidades. Si la entidad NO se menciona en la oración
  objetivo y la recuperas del contexto (sujeto elidido, como en "Ingresa a la Escuela
  Militar"), surface=null. NUNCA inventes un marcador como "[implícito]" ni copies texto
  que no esté en la oración objetivo.
- canonical_guess: la forma más completa y precisa inferible del contexto (nombre completo,
  lugar completo, sigla expandida).
- Las FECHAS y las CANTIDADES nunca son entidades: una fecha va en temporal; una cifra sola
  ("629.082 matriculados") es un valor, no un nodo.
- object es OPCIONAL: si el verbo es intransitivo y no hay objeto real ("X falleció",
  "X nació"), object=null. No inventes un objeto, ni repitas el sujeto, ni uses la fecha o
  un título/aposición del sujeto ("el Ministro X") como objeto. Si hay complementos reales
  (causa, lugar), añádelos como tripletas binarias ("X" — "morir de/en" — "Y").

PREDICADO
- predicate_raw: SOLO la relación (verbo o frase relacional), tal como aparece, sin tokens
  del sujeto ni del objeto, concisa y SIN normalizar. Si la relación se expresa por
  convención y no por un verbo ("(Lugar, año - Lugar, año)", aposiciones, "Hijo de X"), usa
  un infinitivo breve ("nacer en", "morir en", "ser hijo de"); no copies puntuación.

"""

CONTEXT_UNIT_CONTEXT = """CONTEXTO
- Resuelve correferencias y sujetos/objetos implícitos con el contexto ("él", "lo", "Se",
  "ese cargo" => la entidad concreta) e indica en notes qué resolviste.

"""

RULES_TEMPORAL = """TEMPORALIDAD
- Ancla el hecho en el tiempo siempre que puedas, incluso parentesco o matrimonio si admiten
  una fecha o un inicio.
- explicit=true si la fecha está en la oración objetivo; explicit=false si la infieres del
  contexto (fecha heredada, o rango acotado por el lapso vital o eventos cercanos). No
  inventes una fecha precisa: si solo puedes acotar, usa un rango (kind="period",
  value="1900/1904").
- kind="unknown" si el hecho ocurre en el tiempo pero no puedes acotarlo; kind="atemporal"
  solo si la relación no tiene ubicación temporal alguna. En ambos, value=null.
"""

