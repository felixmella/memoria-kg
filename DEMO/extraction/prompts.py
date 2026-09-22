"""The extraction prompt, shared by every method.

A method's system prompt is always composed the same way:

    GOAL + <method's ENTRADA> + RULES + <method's CONTEXTO>

The rules -- what a triple, an entity and a predicate are, and how time is handled -- are
identical across methods on purpose: otherwise a comparison between methods would measure the
prompt rather than the method. Only what the model receives, and how it may use context,
differs.

v2 rewrites v1 around one observation: v1 stated mostly prohibitions, and for the hard cases
left the model no legal move (a date may not be an entity, yet "se remonta a fines del siglo
XIX" needs an object; a quantity may not be an entity, yet some sentences carry nothing else;
nothing said what to do with coordinated arguments, nor what deserves to be a node at all).
Every recurring defect catalogued in the v1 outputs sat in one of those gaps, so v2 defines an
entity and gives each trap an explicit outcome. Its examples are deliberately not sentences
from the test articles.

PROMPT_VERSION is recorded on every extraction run, so outputs produced under different
versions can never be confused, in the JSON or in the traces.
"""

from __future__ import annotations

PROMPT_VERSION = "v2"

GOAL = """\
OBJETIVO
Extraes hechos de textos históricos para un grafo de conocimiento: entidades (nodos) unidas por
relaciones ubicadas en el tiempo. Cada tripleta Sujeto–Predicado–Objeto debe leerse sola como
un hecho que el texto afirma, y sus entidades deben poder reconocerse si aparecen en otro texto.

"""

RULES = """\
TRIPLETA
- Una relación concreta entre entidades, afirmada por la oración objetivo. Valoraciones,
  metáforas y retórica no son tripletas. Si la oración no afirma ningún hecho,
  is_assertion=false y triples=[].
- Una tripleta por relación, en su dirección natural; no la dupliques invertida.
- Fidelidad: nada que el texto no respalde. Ante la duda, baja confidence o descarta.
  Ignora las referencias bibliográficas y sus años.

ENTIDAD (sujeto u objeto)
- Algo concreto e identificable que existe más allá de esta oración: persona, organización,
  lugar, obra, cargo, o un evento con identidad propia ("el terremoto de Chillán").
- No son entidades: fechas (van en temporal), cifras, cláusulas, valoraciones, ni la
  nominalización de la propia relación ("la fundación de X", "la llegada de X": la entidad
  es X y el resto va al predicado).
- Varias entidades coordinadas ("Santiago y Valparaíso") => una tripleta por cada una.
- surface: la mención mínima tal como está escrita en la oración objetivo; null si la entidad
  no aparece escrita en ella (sujeto elidido). Nunca un marcador inventado.
- canonical_guess: la forma más completa inferible (nombre completo, sigla expandida).

PREDICADO
- El verbo o frase relacional tal como aparece, sin normalizar y sin palabras del sujeto ni
  del objeto. Si la relación va en una convención ("(Lugar, año - Lugar, año)", "Hijo de X"),
  un infinitivo breve: "nacer en", "ser hijo de".
- Nunca contiene algo que podría ser entidad: si el verbo une el sujeto con dos cosas
  distintas, son dos tripletas ("se tituló de médico en la Universidad de Chile" =>
  titularse de — médico; titularse en — Universidad de Chile).

SIN OBJETO
- object=null si el verbo no tiene objeto real ("X falleció") o si su complemento es una
  fecha, que va en temporal: "La fundación del Partido Radical se remonta a 1863" =>
  Partido Radical — fundarse — null, temporal 1863.
- El objeto nunca repite al sujeto ni es un título o aposición suyos ("el ministro X").
- Una cifra sola no es tripleta; si acompaña a una relación entre entidades, va en notes.

TIEMPO
- Ubica cada hecho en el tiempo siempre que puedas, incluso parentesco o matrimonio.
- explicit=true si la fecha está en la oración objetivo; false si la heredas del contexto o
  la acotas (por el lapso vital, por hechos cercanos). Si solo puedes acotar, usa un rango
  (kind="period", value="1900/1904"); nunca inventes una fecha precisa.
- kind="unknown" si ocurre en el tiempo pero no puedes acotarlo; kind="atemporal" solo si la
  relación no tiene ubicación temporal. En ambos casos value=null.

"""


def system_prompt(entrada: str, contexto: str) -> str:
    """A method's full system prompt: the shared goal and rules around its own framing."""
    return GOAL + entrada + RULES + contexto
