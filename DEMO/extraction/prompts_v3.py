"""The prompts of the document-graph extraction (prompt v3), one per step.

Composed by parts like the v2 prompt (`prompts.py`):

    step 1, inventory:   GOAL + ENTRADA + ENTIDAD + INVENTARIO + example
    step 2, statements:  GOAL + ENTRADA + ENTIDAD + AFIRMACION + PREDICADO + ROLES + VALORES
                         + TIEMPO + SALIDA + example

Both steps share the definition of an entity and the example document. The rules are those of
the plan (IMPLEMENTATION_PLAN.md, section 5), but none of its illustrations: those come from
the pilot documents, which are the evaluation set. The example here is an invented minisite,
and the phrases inside the rules are about it or about things no pilot document mentions.

Every field of the answer is described in the prompt text. The JSON schema sent with the call
constrains the answer, but a server may use it only for that and never show the model its
descriptions.

Prompt v4 (the revision of 2026-11-24, REVISION_PLAN.md section 7) adds `known_as` to the
inventory, types prizes as OTHER, and two rules of time: a fact mentioned in passing does not
take a chronology entry's date, and an age or a dated event dates a fact. The example minisite
shows both. The module keeps its name: "v3" is the schema version it writes.

The v4 text is the final one: it is frozen with the process (git tag `process-final`) and
recorded as `final`. The runs of the revision, made with the same text, recorded `v4`.

The user message is ordered for the provider's prompt cache: topic, document and inventory
first, identical in every step-2 call of a document, and what changes (entities added since,
the units to answer) last.
"""

from __future__ import annotations

from typing import Iterable, List

PROMPT_VERSION = "final"

PART_TITLES = {"presentacion": "PRESENTACIÓN", "cronologia": "CRONOLOGÍA"}


# --------------------------------------------------------------------------------------
# Rendering: how the document and the inventory are shown to the model
# --------------------------------------------------------------------------------------


def render_document(units: Iterable) -> str:
    """The numbered units, under the title of their part. A unit is shown on one line: a
    chronology entry is a date, a line break and the event."""
    lines: List[str] = []
    part = None
    for u in units:
        if u.part != part:
            part = u.part
            lines.append(("\n" if lines else "") + PART_TITLES.get(part, part.upper()))
        lines.append(f"[{u.unit_index}] {' '.join(u.text.split())}")
    return "\n".join(lines)


def render_inventory(entries: Iterable) -> str:
    lines = []
    for e in entries:
        forms = ", ".join(f'"{f}"' for f in e.forms)
        lines.append(f"{e.id} · {e.type.value} · {e.name} · formas: {forms}")
    return "\n".join(lines) or "(vacío)"


# --------------------------------------------------------------------------------------
# Shared parts
# --------------------------------------------------------------------------------------

GOAL = """\
OBJETIVO
Lees un documento histórico para construir un grafo de conocimiento. El documento es un
minisitio: su presentación y, si la tiene, su cronología. El trabajo se hace en dos pasos:
primero el INVENTARIO de las entidades del documento, después las AFIRMACIONES que cada unidad
establece sobre ellas.

"""

ENTIDAD = """\
ENTIDAD
- Es entidad lo que otro texto podría nombrar. Prueba práctica: ¿podría ser el título de un
  artículo? Lo son las personas, las organizaciones, los lugares, las obras, los cargos con
  denominación propia ("Visitadora General de Escuelas") y los eventos y períodos con nombre
  ("el terremoto de Valdivia", "la Guerra del Pacífico", "gobierno de Manuel Montt").
- No lo son: las fechas, las cantidades, las valoraciones, las descripciones ("una maestra
  incansable"), las ocupaciones genéricas ("médico", "inspectora") ni la nominalización de un
  hecho sin nombre propio ("la apertura de la biblioteca", "su llegada a Lima").
- Un aspecto, una parte o un período de otra entidad es entidad solo si pasa la misma prueba:
  "gobierno de Manuel Montt" sí, porque es un período con nombre; "la obra de Manuel Montt" o
  "la carrera de Manuel Montt" no.
- En caso de duda, no es entidad. Lo que queda fuera todavía puede aparecer como literal en
  una afirmación.
- Tipos: PERSON persona · ORG organización, institución o agrupación · PLACE lugar · EVENT
  evento o período con nombre · WORK obra o publicación · ROLE cargo con denominación propia
  · OTHER solo si ninguno calza. Un premio, una beca o una distinción es siempre OTHER: su
  entrega a alguien es un hecho, no un evento.

"""

FORMATO_TIEMPO = """\
- value: '1833', '1833-09', '1833-09-11', 'XIX' (un siglo) o un rango '1900/1904' ('1941/..' si
  sigue abierto). null si kind es unknown o atemporal.
- kind: year, date, century o period según value; unknown si ocurre en el tiempo pero no
  puedes acotarlo; atemporal solo si no tiene ubicación temporal.
- explicit: true si la fecha está escrita en la propia unidad; false si la tomas del resto del
  documento o la acotas.
- raw_mention: la expresión temporal tal como está escrita, o null.
"""

# --------------------------------------------------------------------------------------
# The example: an invented minisite, worked through both steps
# --------------------------------------------------------------------------------------

EJEMPLO_DOCUMENTO = """\
TEMA: Elena Marchant Rivas (1871-1934)

PRESENTACIÓN
[0] Elena Marchant Rivas (Quillota, 1871 - Santiago, 1934) fue una educadora y escritora.
[1] A los dieciocho años se trasladó a Santiago, donde logró ingresar a la Escuela Normal de Preceptoras.
[2] Trabajó como inspectora en el Liceo de Niñas de Quillota, y en 1901 fue directora de ese establecimiento.
[3] Colaboró con la revista La Aurora y el diario El Porvenir.
[4] En 1905 fue designada Visitadora General de Escuelas por el presidente Ramón Cifuentes.
[5] Su prosa, sobria y luminosa, sigue conmoviendo a quienes la leen.
[6] El inspector Darío Lagos informó al Ministerio de Instrucción que la escuela carecía de libros, y ella gestionó la apertura de la Biblioteca Popular de Quillota.

CRONOLOGÍA
[7] 1910 Viaja a Lima y Buenos Aires.
[8] 1915 Se casa con el médico Julio Barros, nacido en Lima. Dona su biblioteca a la Escuela Normal de Preceptoras.
[9] 1920 Es elegida presidenta de la Sociedad de Maestras de Aconcagua.
[10] 1934 Es sepultada en el Cementerio General."""

EJEMPLO_INVENTARIO = """\
e1 · PERSON · Elena Marchant Rivas · formas: "Elena Marchant Rivas"
e2 · PLACE · Quillota · formas: "Quillota"
e3 · PLACE · Santiago · formas: "Santiago"
e4 · ORG · Escuela Normal de Preceptoras · formas: "Escuela Normal de Preceptoras"
e5 · ORG · Liceo de Niñas de Quillota · formas: "Liceo de Niñas de Quillota", "ese establecimiento"
e6 · WORK · revista La Aurora · formas: "la revista La Aurora"
e7 · WORK · diario El Porvenir · formas: "el diario El Porvenir"
e8 · ROLE · Visitadora General de Escuelas · formas: "Visitadora General de Escuelas"
e9 · PERSON · Ramón Cifuentes · formas: "el presidente Ramón Cifuentes"
e10 · PERSON · Darío Lagos · formas: "El inspector Darío Lagos"
e11 · ORG · Ministerio de Instrucción · formas: "Ministerio de Instrucción"
e12 · ORG · Biblioteca Popular de Quillota · formas: "Biblioteca Popular de Quillota"
e13 · PLACE · Lima · formas: "Lima"
e14 · PLACE · Buenos Aires · formas: "Buenos Aires"
e15 · PERSON · Julio Barros · formas: "el médico Julio Barros"
e16 · ORG · Sociedad de Maestras de Aconcagua · formas: "Sociedad de Maestras de Aconcagua"
e17 · PLACE · Cementerio General · formas: "Cementerio General"
""".rstrip()

EJEMPLO_FUERA = """\
Quedan fuera: "educadora", "escritora", "inspectora", "directora" y "presidenta" (ocupaciones
genéricas), "su prosa", "la escuela" (no tiene nombre), "su biblioteca", "la apertura de la
Biblioteca Popular de Quillota" (nominalización de un hecho: la entidad es la biblioteca) y
todas las fechas."""

# --------------------------------------------------------------------------------------
# Step 1: inventory
# --------------------------------------------------------------------------------------

ENTRADA_INVENTARIO = """\
ENTRADA
Este es el paso 1. Recibes el TEMA y el DOCUMENTO completo con sus unidades numeradas: las
oraciones de la PRESENTACIÓN y las entradas de la CRONOLOGÍA (cada entrada empieza con su
fecha). Devuelves en "entities" las entidades de las UNIDADES A INVENTARIAR. Un documento
largo se inventaría por tramos: entonces recibes también el INVENTARIO HASTA AHORA.

"""

INVENTARIO = """\
INVENTARIO
- Recorre las UNIDADES A INVENTARIAR y declara cada entidad UNA sola vez, aunque el
  documento la nombre de varias maneras o escriba su nombre de dos formas ("Ministro de
  Marina" y "ministro de la Marina" son una entidad con dos formas).
- Si recibes un INVENTARIO HASTA AHORA, declara solo las entidades que faltan en él y no
  repitas ninguna de las que ya están, aunque vuelvan a aparecer en tus unidades.
- id: e1, e2, e3, ... en el orden en que aparecen; con un INVENTARIO HASTA AHORA, continúa su
  numeración.
- name: la forma más completa del nombre que está ESCRITA en el documento, sin el artículo
  inicial. No la completes con lo que sabes: si el documento solo dice "Partido Liberal", el
  nombre no es "Partido Liberal de Chile".
- type: uno de los tipos de arriba.
- forms: todas las expresiones con que el documento, en cualquiera de sus unidades, nombra a
  la entidad, copiadas tal como están escritas: el nombre completo, las formas cortas ("Marchant") y las descripciones que
  la refieren ("ese establecimiento", "la educadora"). Sin pronombres ("ella", "lo", "su").
- known_as: si el documento escribe solo una parte del nombre, un seudónimo o un apodo, y sabes
  el nombre completo con que se conoce a la entidad, escríbelo aquí ("el Maestro Lagos" =>
  "Darío Lagos Ortúzar"). null en los demás casos, que son casi todos.
- description: una frase breve que identifique a la entidad (quién o qué es, de dónde, de
  cuándo). Aquí sí puedes usar lo que sabes. null si no tienes nada que agregar.
- time: solo para eventos y períodos con nombre, su fecha o intervalo; null en los demás.
""" + "\n".join("  " + line for line in FORMATO_TIEMPO.splitlines()) + "\n\n"

INVENTORY_SYSTEM = (
    GOAL + ENTRADA_INVENTARIO + ENTIDAD + INVENTARIO
    + "EJEMPLO (documento inventado)\n" + EJEMPLO_DOCUMENTO
    + "\n\nSu inventario (se muestran id, type, name y forms):\n" + EJEMPLO_INVENTARIO
    + "\n" + EJEMPLO_FUERA + "\n"
)

# Identical in every inventory call of one document.
INVENTORY_PREFIX = """\
TEMA: {topic}

DOCUMENTO
{document}
"""

SO_FAR = """\

INVENTARIO HASTA AHORA
{inventory}
"""

INVENTORY_REQUEST = """\

UNIDADES A INVENTARIAR: de la {first} a la {last}"""


def inventory_user(prefix: str, first: int, last: int, so_far: str = "") -> str:
    """The user message of one inventory call: the document, what earlier calls declared,
    and the stretch of units this call inventories."""
    return (prefix + (SO_FAR.format(inventory=so_far) if so_far else "")
            + INVENTORY_REQUEST.format(first=first, last=last))

# --------------------------------------------------------------------------------------
# Step 2: statements
# --------------------------------------------------------------------------------------

ENTRADA_AFIRMACIONES = """\
ENTRADA
Este es el paso 2. Recibes el TEMA, el DOCUMENTO completo con sus unidades numeradas (las
oraciones de la PRESENTACIÓN y las entradas de la CRONOLOGÍA; cada entrada empieza con su
fecha), el INVENTARIO de sus entidades y las UNIDADES A RESPONDER. Devuelves en "units" un
resultado por CADA unidad de esa lista, y solo de esa lista, también si la unidad no afirma
nada (has_statements=false, statements=[]).

"""

AFIRMACION = """\
AFIRMACIÓN
- Una afirmación por cada hecho que la unidad establece: qué ocurrió, con qué participantes
  y cuándo. Una unidad puede afirmar varios hechos o ninguno.
- Cada afirmación pertenece a UNA unidad: la que contiene su predicado. El resto del documento
  y el TEMA sirven para resolver lo implícito (sujetos elididos, pronombres, fechas); anota en
  notes lo que resolviste así.
- Los participantes coordinados que comparten todo lo demás van en UNA afirmación, con el rol
  repetido. Si el texto les da fechas distintas u otros participantes distintos, van en
  afirmaciones separadas.
- No afirmes como hecho lo que el texto solo presenta como propuesto, intentado, prometido o
  promovido: el verbo o el sustantivo que lo dice se conserva en el predicado.
- Toda afirmación tiene al menos un participante que es una entidad. Un hecho en que no
  participa ninguna ("la inflación iba en aumento", "los estudiantes iniciaron una huelga") no
  se extrae; tampoco declares como entidad algo que no lo es para poder extraerlo.
- Las valoraciones, las metáforas y la retórica no se extraen. Ignora las referencias
  bibliográficas y sus años.
- Fidelidad: nada que el texto no respalde. Ante la duda, baja confidence o no lo extraigas.

"""

PREDICADO = """\
PREDICADO
- predicate_text: la expresión verbal copiada tal como está en la unidad ("fue designada",
  "logró ingresar"). null si la unidad no tiene verbo para ese hecho.
- predicate: el predicado normalizado: en infinitivo, en voz activa, en minúsculas y sin la
  preposición que introduce a un argumento ("ingresar", no "ingresar a").
- Una pasiva se escribe como su activa: "fue designada" y "es designado por" => designar.
  También la pasiva con "se": "se inauguró el puente" => inaugurar.
- El "se" de un verbo pronominal se conserva: casarse, trasladarse, graduarse.
- Se normaliza la forma, no el vocabulario: no cambies una palabra por un sinónimo.
- El auxiliar que no cambia lo afirmado se omite: "logró ingresar" => ingresar; "debió
  renunciar", "se vio obligado a renunciar" => renunciar; "acabó por apoyar" => apoyar. El
  verbo que sí lo cambia se conserva: intentar, prometer, proponer, promover.
- Es el infinitivo del verbo aunque su participio sea irregular: "fue electo" => elegir, "fue
  impreso" => imprimir.
- Si el texto niega el hecho, el predicado conserva la negación: "no aceptó el cargo" => no
  aceptar. Nunca escribas como ocurrido lo que el texto niega.
- Si el hecho no tiene verbo, porque va en una convención como "(Quillota, 1871 - Santiago,
  1934)" o en una entrada sin verbo, usa un infinitivo breve (nacer, morir) y
  predicate_text=null.
- Copia con exactitud: predicate_text y los literales deben poder encontrarse letra por letra
  en la unidad.

"""

ROLES = """\
ROLES
Cada argumento tiene un role y un valor. Los roles se deciden leyendo el hecho en voz activa.
- sujeto: quien realiza el hecho; si nadie lo realiza, aquel de quien se predica.
- objeto: aquello sobre lo que el hecho recae directamente.
- un marcador: si el texto introduce al argumento con una preposición o una partícula, el
  role es ese marcador, copiado de la unidad en minúsculas y con las contracciones deshechas
  ("al" => a, "del" => de). Una locución se copia completa: "junto a", "a través de".
- atributo: un argumento sin marcador que no es sujeto ni objeto ("la designaron Visitadora").
- El agente de una pasiva es el sujeto, y su "por" no se copia: "fue designada por el
  presidente Ramón Cifuentes" => sujeto: e9, nunca por: e9. En una pasiva sin agente nadie es
  sujeto, y la persona o cosa afectada es el objeto: en "fue elegida presidenta", "es
  ascendido a capitán" y "se creó la escuela", ella, él y la escuela son objeto.
- La "a" que acompaña a un objeto directo de persona no es un marcador: en "designó a Elena
  Marchant", ella es el objeto. La "a" de un destinatario sí lo es: "donó su biblioteca a la
  escuela" => a.
- El marcador no se interpreta: nunca lo traduzcas a "lugar", "causa" o "instrumento".
- Un role puede repetirse: con valores coordinados, y cuando un mismo marcador introduce cosas
  distintas. Si la coordinación omite el marcador, se repite: en "viaja a Lima y Buenos
  Aires", ambas ciudades llevan a.

"""

VALORES = """\
VALORES
Para cada expresión que participa en el hecho vale la primera regla que calce:
1. Es una expresión de tiempo => va en time y no es un argumento. La excepción son los
   eventos y períodos del inventario, que son entidades.
2. Es una entidad del inventario => entity con su id.
3. Es una oración subordinada con lo que alguien dijo, propuso o decidió => literal, sin la
   conjunción ("informó que la escuela carecía de libros" => "la escuela carecía de libros").
4. Es un grupo nominal que no es entidad pero contiene una => su sustantivo principal pasa a
   predicate, junto con lo que lo une al verbo, y cada complemento queda como argumento con su
   propio marcador: "fue directora de ese establecimiento" => ser directora {de: e5};
   "gestionó la apertura de la Biblioteca Popular" => gestionar la apertura {de: e12}.
5. Cualquier otra cosa => literal.
- Un literal es un fragmento continuo copiado de la unidad, sin comillas y sin la preposición
  que lo introduce ("reprimió a la oposición" => objeto: "la oposición").
- Un literal no contiene entidades del inventario. Antes de escribir un literal, comprueba
  que no incluya ningún nombre ni forma del INVENTARIO. Si incluye uno, sepáralo con la regla
  4 en vez de copiar la expresión entera: no {objeto: "la apertura de la Biblioteca Popular de
  Quillota"}, sino gestionar la apertura {de: e12}; no {a: "inspectora del Liceo de Niñas"},
  sino ascender a inspectora {de: e5}. Dos entidades coordinadas tampoco van juntas en un
  literal: "entre Lima y Buenos Aires" => entre: e13, entre: e14. La única excepción es la
  subordinada de la regla 3.
- Un pronombre o un relativo ("que", "quien", "ella", "lo") nunca es un valor: escribe
  aquello a lo que se refiere.
- La regla 4 vale igual después de "ser" o "estar". Si lo que sigue al verbo no contiene
  ninguna entidad, es un literal con role atributo: "fue una educadora" => ser {atributo:
  "educadora"}.
- Un cargo es entidad si el texto lo nombra con su denominación y la expresión no contiene
  otra entidad ("Visitadora General de Escuelas"). Si contiene otra, vale la regla 4 ("cónsul
  en Lima" => el sustantivo "cónsul" pasa a predicate y Lima lleva en). Si es una ocupación
  genérica ("médico", "inspectora"), es un literal.
- Entre entidad y literal, ante la duda, literal.
- Si falta en el inventario una entidad que cumple la definición, cítala con un id provisional
  (n1, n2, ...) y declárala en new_entities con los campos del inventario. No vuelvas a
  declarar las que ya están.

"""

TIEMPO = """\
TIEMPO (campo time de cada afirmación)
- Ubica cada hecho en el tiempo siempre que puedas, también un parentesco o un matrimonio.
  Si solo puedes acotarlo (por el lapso vital, por hechos cercanos), usa un rango con
  explicit=false; nunca inventes una fecha precisa.
- En una entrada de cronología, la fecha inicial es la fecha de sus hechos (explicit=true).
- Un hecho que la unidad solo menciona de paso, en un participio, una relativa o una aposición
  ("el médico Julio Barros, nacido en Lima"), no toma la fecha de la entrada ni la de la
  oración: lleva la suya si el texto la da ("fundada ese año") y si no, unknown o un rango que
  puedas acotar.
- Una edad ("a los dieciocho años") o un hecho fechado ("al estallar la guerra") permiten
  calcular la fecha: úsala con explicit=false.
- Una fecha nunca es un argumento ni una entidad.
""" + FORMATO_TIEMPO + "\n"

SALIDA = """\
SALIDA
- units: un elemento por cada unidad pedida, con unit (su número), has_statements y
  statements.
- Cada afirmación: predicate_text, predicate, args, time, confidence (de 0 a 1: cuán seguro
  es que el texto la afirma) y notes (lo que resolviste con el contexto, o null).
- Cada argumento: role, entity y literal. Exactamente uno de entity y literal tiene valor; el
  otro es null.
- new_entities: las entidades que faltaban en el inventario. Lo normal es que sea [].

"""

EJEMPLO_AFIRMACIONES = """\
Sus afirmaciones, en notación abreviada: predicate {role: valor, ...}, time.value. Un valor
entre comillas es un literal; un id es una entidad.
[0] ser {sujeto: e1, atributo: "educadora", atributo: "escritora"}, 1871/1934
    nacer {sujeto: e1, atributo: e2}, 1871
    morir {sujeto: e1, atributo: e3}, 1934
    (nacer y morir van en una convención sin verbo: predicate_text=null. Los lugares no tienen
    marcador en el texto, por eso llevan atributo. El rango de "ser" se acota por su vida:
    explicit=false)
[1] trasladarse {sujeto: e1, a: e3}, 1889
    ingresar {sujeto: e1, a: e4}, 1889
    (verbo pronominal; "logró" se omite; la edad y el año de nacimiento dan 1889, con
    explicit=false)
[2] trabajar {sujeto: e1, como: "inspectora", en: e5}
    ser directora {sujeto: e1, de: e5}, 1901
    (un literal con su marcador; "ese establecimiento" es una forma de e5; regla 4)
[3] colaborar {sujeto: e1, con: e6, con: e7}
    (participantes coordinados: una afirmación, el marcador repetido)
[4] designar {sujeto: e9, objeto: e1, atributo: e8}, 1905
    (pasiva con agente: el agente es el sujeto y su "por" no se copia)
[5] sin afirmaciones: has_statements=false
    (una valoración)
[6] informar {sujeto: e10, a: e11, objeto: "la escuela carecía de libros"}
    gestionar la apertura {sujeto: e1, de: e12}
    (una subordinada como contenido, sin "que"; regla 4)
[7] viajar {sujeto: e1, a: e13, a: e14}, 1910
    (el marcador omitido por la coordinación se repite)
[8] casarse {sujeto: e1, con: e15}, 1915
    nacer {sujeto: e15, en: e13}
    donar {sujeto: e1, objeto: "su biblioteca", a: e4}, 1915
    (el nacimiento va de paso: la entrada no lo fecha, y su time es unknown)
[9] elegir presidenta {objeto: e1, de: e16}, 1920
    (pasiva sin agente: nadie es sujeto y la elegida es el objeto; regla 4)
[10] sepultar {objeto: e1, en: e17}, 1934
    (pasiva sin agente)

El resultado de la unidad 4 completo, como va en "units":
{"unit": 4, "has_statements": true, "statements": [{"predicate_text": "fue designada",
"predicate": "designar", "args": [{"role": "sujeto", "entity": "e9", "literal": null},
{"role": "objeto", "entity": "e1", "literal": null}, {"role": "atributo", "entity": "e8",
"literal": null}], "time": {"value": "1905", "kind": "year", "explicit": true, "raw_mention":
"En 1905"}, "confidence": 0.95, "notes": "La designada, elidida en la unidad, es Elena Marchant
Rivas."}]}
"""

STATEMENTS_SYSTEM = (
    GOAL + ENTRADA_AFIRMACIONES + ENTIDAD + AFIRMACION + PREDICADO + ROLES + VALORES + TIEMPO
    + SALIDA
    + "EJEMPLO (documento inventado)\n" + EJEMPLO_DOCUMENTO
    + "\n\nINVENTARIO\n" + EJEMPLO_INVENTARIO + "\n\n" + EJEMPLO_AFIRMACIONES
)

# Identical in every step-2 call of one document.
STATEMENTS_PREFIX = """\
TEMA: {topic}

DOCUMENTO
{document}

INVENTARIO
{inventory}
"""

ADDED = """\

ENTIDADES AGREGADAS AL INVENTARIO (declaradas después; úsalas igual que las demás)
{added}
"""

REQUEST = """\

UNIDADES A RESPONDER: {units}"""

GLEANING = """\

YA EXTRAÍDO de estas unidades en una pasada anterior:
{found}

UNIDADES A RESPONDER: {units}
Devuelve SOLO las afirmaciones que falten, sin repetir ni reformular las anteriores. Lo
esperable es que la mayoría de las unidades no tenga nada nuevo (has_statements=false): no
inventes para rellenar."""


CORRECTION = """

CORRECCIÓN
En una respuesta anterior, estas afirmaciones quedaron sin ningún participante que sea una
entidad, porque dejaron una entidad del INVENTARIO dentro de un literal, y así no se pueden
conectar al grafo:
{correction}
Responde de nuevo cada una de las UNIDADES A RESPONDER, con todas sus afirmaciones. Aplica la
regla 4 de VALORES: la entidad va como argumento con su id y el sustantivo que la rige pasa al
predicado, sin perder nada de lo que el literal decía: "gestionó la apertura de la Biblioteca
Popular" => gestionar la apertura {{de: e12}}, nunca gestionar {{objeto: e12}}, que afirmaría otro
hecho. Si el hecho es una valoración o no tiene ningún participante que sea una entidad, no lo
extraigas."""


def statements_user(prefix: str, units: List[int], added: str = "", found: str = "",
                    correction: str = "") -> str:
    """The user message of one step-2 call: the document's fixed prefix, then what changes.

    `added` are the entities declared since the inventory, `found` what an earlier pass
    extracted from these units (a gleaning call when given), `correction` the statements of
    an earlier answer that left an entity inside a literal (a retry).
    """
    asked = ", ".join(str(u) for u in units)
    text = prefix + (ADDED.format(added=added) if added else "")
    if found:
        return text + GLEANING.format(found=found, units=asked)
    text += CORRECTION.format(correction=correction) if correction else ""
    return text + REQUEST.format(units=asked)
