"""The step-2 prompt of the triple method (`--method document-triples`).

The triple method is the document graph restricted to two arguments, built for a controlled
comparison (REVISION_PLAN.md, section 3): it reads the same units of the same minisite, starts
from the paired document-graph run's inventory, and answers in the same spirit, but each
answer is a triple: a subject, a normalized predicate, and an object or nothing.

Everything a triple can share with a statement is shared: the definition of an entity, the
rules of time, the literal and pronoun rules, the invented example minisite and its inventory.
What differs is what a triple cannot hold:

- a fact with more than two participants becomes several triples, as triple extraction
  usually does, each joining two participants the text relates; most often the subject with
  each of the others;
- the predicate carries the preposition that introduces its object («casarse con»), since a
  triple has no role to put it in;
- the voice follows the triple's own subject: active when the subject performs the fact,
  passive when it undergoes it («ser elegido presidenta de»). A triple has no empty subject:
  a passive without an agent takes the affected participant as its subject.

The last point departs from the plan's wording ("infinitive, active voice"): with an active
predicate and no agent, «es elegida presidenta de la Sociedad» would leave two triples with
no subject and lose the link between the two participants, which no reasonable triple
extractor does.
"""

from __future__ import annotations

from .prompts_v3 import (
    EJEMPLO_DOCUMENTO,
    EJEMPLO_INVENTARIO,
    ENTIDAD,
    PROMPT_VERSION as _BASE_VERSION,
    TIEMPO,
)

PROMPT_VERSION = f"triples-{_BASE_VERSION}"

GOAL = """\
OBJETIVO
Lees un documento histórico para construir un grafo de conocimiento hecho de TRIPLETAS. El
documento es un minisitio: su presentación y, si la tiene, su cronología. El INVENTARIO de las
entidades del documento ya está hecho; ahora escribes las TRIPLETAS que cada unidad establece
sobre ellas: sujeto, predicado y objeto.

"""

ENTRADA = """\
ENTRADA
Recibes el TEMA, el DOCUMENTO completo con sus unidades numeradas (las oraciones de la
PRESENTACIÓN y las entradas de la CRONOLOGÍA; cada entrada empieza con su fecha), el
INVENTARIO de sus entidades y las UNIDADES A RESPONDER. Devuelves en "units" un resultado por
CADA unidad de esa lista, y solo de esa lista, también si la unidad no afirma nada
(has_statements=false, statements=[]).

"""

TRIPLETA = """\
TRIPLETA
- Una tripleta une dos participantes de un hecho que la unidad establece: el sujeto y el
  objeto, con el predicado que los relaciona. Un hecho de un solo participante es una
  tripleta sin objeto (objeto=null).
- Un hecho con más de dos participantes se escribe como varias tripletas, una por cada par
  que el texto relaciona, de modo que cada participante quede unido al menos a otro. Lo usual
  es unir al sujeto con cada uno de los demás.
- Cada tripleta pertenece a UNA unidad: la que contiene su predicado. El resto del documento
  y el TEMA sirven para resolver lo implícito (sujetos elididos, pronombres, fechas); anota en
  notes lo que resolviste así.
- Los participantes coordinados van en tripletas separadas, una por participante.
- No afirmes como hecho lo que el texto solo presenta como propuesto, intentado, prometido o
  promovido: el verbo o el sustantivo que lo dice se conserva en el predicado.
- Toda tripleta tiene al menos un participante que es una entidad. Un hecho en que no
  participa ninguna ("la inflación iba en aumento") no se extrae; tampoco declares como
  entidad algo que no lo es para poder extraerlo.
- Las valoraciones, las metáforas y la retórica no se extraen. Ignora las referencias
  bibliográficas y sus años.
- Fidelidad: nada que el texto no respalde. Ante la duda, baja confidence o no lo extraigas.

"""

PREDICADO = """\
PREDICADO
- predicate_text: la expresión verbal copiada tal como está en la unidad ("fue designada",
  "logró ingresar"). null si la unidad no tiene verbo para ese hecho.
- predicate: el predicado normalizado, en infinitivo y en minúsculas. Lleva la preposición con
  que el texto introduce al objeto ("ingresar a", "casarse con"); ninguna si el objeto es
  directo ("fundar"). Si la convención no escribe la preposición, como en "(Quillota, 1871)",
  usa la que la lee ("nacer en").
- La voz sigue al sujeto de la tripleta: activa si el sujeto realiza el hecho ("designar");
  pasiva si lo recibe, con el participio en masculino singular ("ser designado", "ser
  elegido presidenta de", "ser sepultado en"). Una pasiva con agente se escribe en activa con
  el agente como sujeto: "fue designada por el presidente Ramón Cifuentes" => sujeto e9,
  designar, objeto e1.
- El "se" de un verbo pronominal se conserva: casarse con, trasladarse a, graduarse en.
- Se normaliza la forma, no el vocabulario: no cambies una palabra por un sinónimo.
- El auxiliar que no cambia lo afirmado se omite: "logró ingresar" => ingresar a; "debió
  renunciar" => renunciar a. El verbo que sí lo cambia se conserva: intentar, prometer,
  proponer, promover.
- Es el infinitivo del verbo aunque su participio sea irregular: "fue electo" => elegir.
- Si el texto niega el hecho, el predicado conserva la negación: "no aceptó el cargo" => no
  aceptar. Nunca escribas como ocurrido lo que el texto niega.
- Si el hecho no tiene verbo, porque va en una convención o en una entrada sin verbo, usa un
  infinitivo breve (nacer en, morir en) y predicate_text=null.
- Copia con exactitud: predicate_text y los literales deben poder encontrarse letra por letra
  en la unidad.

"""

VALORES = """\
VALORES (sujeto y objeto)
Para cada participante de la tripleta vale la primera regla que calce:
1. Es una expresión de tiempo => va en time y no es un participante. La excepción son los
   eventos y períodos del inventario, que son entidades.
2. Es una entidad del inventario => entity con su id.
3. Es una oración subordinada con lo que alguien dijo, propuso o decidió => literal, sin la
   conjunción ("informó que la escuela carecía de libros" => "la escuela carecía de libros").
4. Es un grupo nominal que no es entidad pero contiene una => su sustantivo principal pasa al
   predicado, junto con lo que lo une al verbo, y la entidad queda como participante: "fue
   directora de ese establecimiento" => ser directora de e5; "gestionó la apertura de la
   Biblioteca Popular" => gestionar la apertura de e12.
5. Cualquier otra cosa => literal.
- Un literal es un fragmento continuo copiado de la unidad, sin comillas y sin la preposición
  que lo introduce, que va en el predicado.
- Un literal no contiene entidades del inventario. Antes de escribir un literal, comprueba
  que no incluya ningún nombre ni forma del INVENTARIO. Si incluye uno, sepáralo con la regla
  4 en vez de copiar la expresión entera. La única excepción es la subordinada de la regla 3.
- Un pronombre o un relativo ("que", "quien", "ella", "lo") nunca es un valor: escribe
  aquello a lo que se refiere.
- Un cargo es entidad si el texto lo nombra con su denominación y la expresión no contiene
  otra entidad ("Visitadora General de Escuelas"). Si contiene otra, vale la regla 4. Si es
  una ocupación genérica ("médico", "inspectora"), es un literal.
- Entre entidad y literal, ante la duda, literal.
- Si falta en el inventario una entidad que cumple la definición, cítala con un id provisional
  (n1, n2, ...) y declárala en new_entities con los campos del inventario. No vuelvas a
  declarar las que ya están.

"""

SALIDA = """\
SALIDA
- units: un elemento por cada unidad pedida, con unit (su número), has_statements y
  statements, la lista de sus tripletas.
- Cada tripleta: predicate_text, predicate, sujeto, objeto, time, confidence (de 0 a 1: cuán
  seguro es que el texto la afirma) y notes (lo que resolviste con el contexto, o null).
- sujeto y objeto: entity y literal. Exactamente uno de los dos tiene valor; el otro es null.
  objeto es null cuando la tripleta tiene un solo participante.
- new_entities: las entidades que faltaban en el inventario. Lo normal es que sea [].

"""

EJEMPLO_TRIPLETAS = """\
Sus tripletas, en notación abreviada: sujeto · predicate · objeto, time.value. Un valor entre
comillas es un literal; un id es una entidad; — es un objeto vacío.
[0] e1 · ser · "educadora", 1871/1934
    e1 · ser · "escritora", 1871/1934
    e1 · nacer en · e2, 1871
    e1 · morir en · e3, 1934
    (nacer y morir van en una convención sin verbo: predicate_text=null. El rango de "ser" se
    acota por su vida: explicit=false)
[1] e1 · trasladarse a · e3, 1889
    e1 · ingresar a · e4, 1889
    (verbo pronominal; "logró" se omite; la edad y el año de nacimiento dan 1889, con
    explicit=false)
[2] e1 · trabajar como · "inspectora"
    e1 · trabajar en · e5
    e1 · ser directora de · e5, 1901
    (un hecho con tres participantes son dos tripletas con el mismo sujeto; regla 4)
[3] e1 · colaborar con · e6
    e1 · colaborar con · e7
    (una tripleta por cada participante coordinado)
[4] e9 · designar · e1, 1905
    e1 · ser designado · e8, 1905
    (pasiva con agente: el agente es el sujeto de la tripleta activa; la que une a la
    designada con el cargo va en pasiva)
[5] sin tripletas: has_statements=false
    (una valoración)
[6] e10 · informar a · e11
    e10 · informar · "la escuela carecía de libros"
    e1 · gestionar la apertura de · e12
    (una subordinada como contenido, sin "que"; regla 4)
[7] e1 · viajar a · e13, 1910
    e1 · viajar a · e14, 1910
[8] e1 · casarse con · e15, 1915
    e15 · nacer en · e13
    e1 · donar · "su biblioteca", 1915
    e1 · donar a · e4, 1915
    (el nacimiento va de paso: la entrada no lo fecha, y su time es unknown)
[9] e1 · ser elegido presidenta de · e16, 1920
    (pasiva sin agente: la elegida es el sujeto y el predicado va en pasiva; regla 4)
[10] e1 · ser sepultado en · e17, 1934
    (pasiva sin agente)

El resultado de la unidad 4 completo, como va en "units":
{"unit": 4, "has_statements": true, "statements": [{"predicate_text": "fue designada",
"predicate": "designar", "sujeto": {"entity": "e9", "literal": null}, "objeto": {"entity":
"e1", "literal": null}, "time": {"value": "1905", "kind": "year", "explicit": true,
"raw_mention": "En 1905"}, "confidence": 0.95, "notes": "La designada, elidida en la unidad, es
Elena Marchant Rivas."}, {"predicate_text": "fue designada", "predicate": "ser designado",
"sujeto": {"entity": "e1", "literal": null}, "objeto": {"entity": "e8", "literal": null},
"time": {"value": "1905", "kind": "year", "explicit": true, "raw_mention": "En 1905"},
"confidence": 0.95, "notes": "La designada, elidida en la unidad, es Elena Marchant Rivas."}]}
"""

TRIPLES_SYSTEM = (
    GOAL + ENTRADA + ENTIDAD + TRIPLETA + PREDICADO + VALORES + TIEMPO + SALIDA
    + "EJEMPLO (documento inventado)\n" + EJEMPLO_DOCUMENTO
    + "\n\nINVENTARIO\n" + EJEMPLO_INVENTARIO + "\n\n" + EJEMPLO_TRIPLETAS
)
