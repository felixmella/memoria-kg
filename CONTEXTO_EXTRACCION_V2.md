# Segunda versión de la extracción. Contexto para implementarla

> Documento de trabajo del proyecto «Desarrollo de un Knowledge Graph sobre la Historia Chilena usando IA». No forma parte del informe. Noviembre de 2026.

> **Nota del 16 de noviembre de 2026.** Para implementar vale `IMPLEMENTATION_PLAN.md`, que traduce este documento, lo contrasta con el repositorio y lo reúne con el plan de revisión anterior. Difiere de este en lo que quedó obsoleto al dejar OpenAI: el piloto ya no usa gpt-5.4 y los *embeddings* son otros. Este documento se conserva por su sección 15, que relaciona el diseño con el informe.

## 0. Cómo usar este documento

Describe la segunda versión de la extracción con el detalle necesario para implementarla. Está pensado para entregarse como contexto a una sesión de trabajo sobre el repositorio.

Antes de empezar conviene tener presentes tres cosas.

1. **Sobre el estado del trabajo, este documento manda sobre el informe.** El informe está redactado como versión final y describe la segunda versión como si estuviera en uso. No lo está. La sección 1 indica qué existe y qué no.
2. **Se escribió sin acceso al repositorio.** Lo que dice sobre el código proviene del informe y de lo que declaró el autor. Los nombres de campos, propiedades y aristas son ilustrativos y deben adaptarse a las convenciones del código. Si este documento y el código difieren sobre lo que existe, vale el código.
3. **La primera tarea es contrastar la sección 1 con el repositorio** y reportar al autor las diferencias antes de modificar nada.

Las reglas de trabajo para la sesión son las siguientes.

- Las extracciones, los índices y las instantáneas de `build-01` y `build-02` no se modifican ni se borran. Son la línea base del informe.
- La estructura nueva entra como una versión nueva del esquema de salida. Lo que lee la versión actual debe seguir funcionando.
- Antes de ejecutar llamadas pagadas a una API se estima su costo y se pide confirmación al autor.
- Lo que no cumple una comprobación se registra como anomalía. No se descarta ni se corrige en silencio.
- Los ejemplos que se incluyan en las instrucciones al modelo no pueden provenir de los documentos del piloto, porque el piloto se usa para evaluar.
- Al informe solo entran resultados que provengan de una ejecución registrada.

### En breve

La primera versión le pide al modelo una lista de tripletas sujeto, predicado y objeto. La segunda le pide un **grafo del documento**, que tiene dos partes.

- Un **inventario de entidades**, donde cada entidad del documento se declara una sola vez con un identificador.
- Una lista de **afirmaciones** con un número variable de argumentos. Cada argumento tiene un rol y un valor. El valor es una entidad del inventario o un literal copiado del texto.

Hay tres roles reservados (`sujeto`, `objeto` y `atributo`). Cualquier otro argumento lleva como rol su **marcador**, que es la preposición o partícula con que el texto lo introduce. El predicado se guarda como aparece en el texto y también **normalizado**, en infinitivo y voz activa.

La extracción se hace en dos pasos (inventario y luego afirmaciones) y Python comprueba mecánicamente el resultado contra el texto. En el grafo, cada afirmación es un nodo con una arista por cada entidad que participa en ella. La alineación decide una vez por entidad y documento, y la canonicalización trabaja sobre el predicado normalizado y describe los roles de cada predicado canónico.

La notación compacta que usa este documento, igual a la del informe, es la siguiente.

```text
nombrar {sujeto: Arturo Alessandri Palma, objeto: Pedro Aguirre Cerda, atributo: Ministro del Interior}, 1924
titularse {sujeto: Pedro Aguirre Cerda, como: "profesor de castellano y filosofía", en: Universidad de Chile}, 1900
```

Los literales van entre comillas y lo demás son entidades. Cuando varios valores comparten un rol, la notación puede agruparlos entre corchetes, como hace la tabla 4.4 del informe. Conviene implementar una función que escriba una afirmación en esta notación, porque sirve para los registros, para las instrucciones del juez, para las planillas de revisión y para las pruebas.

## 1. Estado del trabajo

### 1.1 Implementado

Según el informe original y lo que declaró el autor. Verificar cada fila contra el código.

| Componente | Descripción | Informe |
|---|---|---|
| Segmentación | Python divide cada texto en unidades numeradas, con sus posiciones de inicio y fin. Oraciones en las presentaciones y entradas en las cronologías | 4.2 |
| Estructura de salida | Pydantic, versionada, con tres capas (respuesta del modelo, procedencia calculada, metadatos de la ejecución). Las violaciones se registran como anomalías | 4.3.1 |
| Instrucciones v1 y v2 | Ambas piden tripletas. La v2 reescribe la v1 para dar una salida válida a los casos difíciles | 4.3.2 |
| Procedimientos | Por unidad, secuencial y documento completo (con pasadas de revisión opcionales). Los tres escriben la misma estructura | 4.3.3 |
| Ejecución | Modelos de OpenAI por API, trazas en Langfuse, ejecuciones con nombre y un índice | 4.3.4 |
| Modelos locales | Prueba con Qwen 3.5 de 4 y 9 mil millones de parámetros en Ollama | 4.3.4 |
| Carga sin alineación | Entidades y predicados identificados por su texto exacto normalizado | 5.2 |
| Alineación de entidades | Máquina de estados en LangGraph. Coincidencia exacta, cinco candidatos por similitud de *embeddings* (`text-embedding-3-small`), umbral 0,50 y un LLM juez | 5.3 |
| Canonicalización de predicados | Mismo flujo con umbral 0,55. El juez responde igual, ninguno o inverso. Al terminar una carga se redefinen etiqueta y definición | 5.4 |
| Registro de decisiones | Ruta y similitud en cada afirmación, justificación en Langfuse, exportación a planilla | 5.5 |
| Construcciones | `build-01` y `build-02` sobre las mismas extracciones. Instantáneas y copia a Neo4j Aura | 5.1 y 5.6 |

### 1.2 Diseñado y no implementado

| Componente | Informe | Sección de este documento |
|---|---|---|
| Segunda versión de la extracción (inventario, afirmaciones con roles, instrucciones v3, comprobaciones nuevas) | 3.4 y 4.6 | 4 a 8 |
| Modelo del grafo con la arista `ARG`, literales en la afirmación y decisiones en `MENTIONED_IN` | 3.6 | 9.1 |
| Integración del grafo del documento (una decisión por entidad y documento, decisiones agrupadas, canonicalización sobre el predicado normalizado, descripción de roles) | 5.8 | 9.2 a 9.4 |
| Cuatro correcciones al alineador | 5.7 | 10 |
| Ejecución sobre el corpus completo con modelos de pesos abiertos | 4.3.4 | 14 |

### 1.3 Estado desconocido para este documento

Verificar en el repositorio y con el autor.

- La recolección del corpus completo (991 minisitios a noviembre de 2026).
- La interfaz de consulta y visualización (capítulo 6 del informe, sin redactar).
- El conjunto anotado y las herramientas de evaluación (capítulo 7 del informe, sin redactar).
- Si quedó código o experimentos de una extracción alternativa anterior a este diseño. De existir, es exploratorio y no corresponde a lo que aquí se describe.

### 1.4 Correspondencia de nombres

| En el informe | Qué es |
|---|---|
| Primera versión de la extracción | Tripletas. Es lo que existe |
| Segunda versión de la extracción | Grafo del documento. Es lo que se implementa |
| Instrucciones v1 y v2 | Las dos redacciones de las instrucciones de la primera versión |
| Instrucciones v3 | Las instrucciones de la segunda versión. No existen todavía |
| `build-01` | Extracciones de gpt-5.4, alineador inicial, juez gpt-5.4 |
| `build-02` | Las mismas extracciones, alineador con correcciones, juez gpt-5.4-mini |

El repositorio puede usar otros nombres para las versiones del esquema y de las instrucciones. Conviene anotar aquí la correspondencia al revisarlo.

## 2. Vocabulario

| Término | Significado |
|---|---|
| Hecho | Algo que ocurrió o que se sostiene en el mundo según el texto |
| Afirmación | Lo que una oración dice sobre un hecho. Es lo que se extrae |
| Evento | Un hecho con identidad propia, que los textos nombran (el terremoto de Chillán). Es una entidad |
| Minisitio | La unidad de contenido de Memoria Chilena |
| Documento | El texto que se entrega a la extracción como un todo. En la segunda versión reúne la presentación y la cronología de un minisitio. En la primera se procesaban por separado, y por eso el piloto cuenta siete documentos para cuatro minisitios |
| Unidad | Una oración de una presentación o una entrada de una cronología |
| Predicado | La expresión con que el texto enuncia la relación, copiada tal como aparece |
| Predicado normalizado | El núcleo de esa expresión en infinitivo y voz activa, sin marcador |
| Predicado canónico | Un grupo de predicados que el grafo trata como equivalentes, con etiqueta, definición y descripción de roles |
| Inventario | La lista de entidades de un documento, cada una declarada una vez |
| Argumento | Un participante de una afirmación, con su rol y su valor |
| Marcador | La preposición o partícula con que el texto introduce un argumento |
| Literal | Un fragmento del texto que participa en el hecho sin ser una entidad |

## 3. Por qué se cambia

El análisis de `build-01` y `build-02` (sección 4.4 del informe) muestra que la tripleta descansa en tres supuestos que los textos no cumplen.

1. **Un hecho tiene a lo más dos participantes.** Cuando tiene más, el modelo divide el hecho en varias tripletas, mete un participante dentro del predicado o dentro del nombre de una entidad, o lo descarta.
2. **Todo participante es una entidad.** Las descripciones, las cantidades y las citas terminan como nodos que ninguna otra afirmación reutiliza y que en la alineación son candidatos para fusiones erróneas.
3. **La identidad de las entidades se puede resolver después, mención por mención.** La alineación termina reconciliando cada minisitio consigo mismo, con menos contexto del que tuvo el extractor.

La tabla reúne los indicadores de la línea base. Son los que la segunda versión debe mejorar y los que se vuelven a medir en el piloto (sección 12). La última columna es una hipótesis y no un resultado.

| Indicador de la primera versión | Valor | Qué se espera de la segunda |
|---|---|---|
| Documentos, unidades con al menos una tripleta y tripletas | 7, 143 y 363 | Menos afirmaciones que tripletas, sin perder unidades cubiertas |
| Tripletas cuyo predicado es solo un conector | 12 | Ninguna |
| Predicados que terminan en preposición | 237 de 363 (65 %) | Ninguno en el predicado normalizado |
| Predicados que cierran en uno de seis marcadores (en, de, a, por, con, como) | 230 de 363 | Esos marcadores pasan a ser roles |
| Menciones de tipo «otro» en presentaciones | 106 de 517 (21 %) | Baja fuerte, porque pasan a literales |
| Menciones de tipo «otro» en cronologías | 6 de 177 (3 %) | Similar |
| Nombres de entidad distintos | 303 | Menos |
| Nombres que contienen el nombre de otra entidad | 59 | Baja fuerte |
| Decisiones del juez que comparan nombres de un mismo minisitio (`build-02`) | al menos 119 de 203 (59 %) | Ninguna, por construcción |
| Fusiones que unen dos nombres de un mismo minisitio (`build-02`) | 62 de 89 | Ninguna, por construcción |
| Fusiones erróneas catalogadas (`build-02`) | 21, de ellas al menos 16 con una nominalización, un aspecto o una descripción | Menos |
| Predicados canónicos | 178 en `build-01` y 153 en `build-02` | Menos |
| Predicados canónicos usados una sola vez (`build-02`) | 82 de 153 | Menor proporción |
| Afirmaciones con la misma entidad como sujeto y objeto | 3 en `build-01` y 14 en `build-02` (12 por fusión) | Ninguna por fusión |
| Caracteres de salida por carácter de fuente | 7,6 | Menos |
| Anomalías de estructura con gpt-5.4 | 16 en 363 tripletas | No comparable directamente, porque cambian las comprobaciones |
| Costo de la alineación | USD 0,84 en `build-01` y 0,31 en `build-02` | Menos llamadas al juez |

Hay una diferencia sin conciliar en la línea base. Los nombres distintos son 303 según el análisis y 305 según la tabla de construcciones (248 más 57, y 216 más 89). El informe pide además regenerar estos indicadores con una herramienta versionada, porque se calcularon con scripts exploratorios.

## 4. Qué se quiere obtener

### 4.1 Estructura

El esquema siguiente es ilustrativo. Hay que adaptarlo a la estructura versionada que ya existe y conservar de ella las capas de procedencia y de metadatos, la subestructura temporal, la confianza y las notas.

```python
from typing import Optional
from pydantic import BaseModel

RESERVED_ROLES = {"sujeto", "objeto", "atributo"}


class EntityEntry(BaseModel):
    id: str                             # local al documento: "e1", "e2", ...
    name: str                           # la forma más completa escrita en el documento
    type: str                           # la enumeración de tipos de la primera versión
    forms: list[str]                    # expresiones con que el documento la nombra, copiadas
    description: Optional[str] = None   # pista para la alineación, no es conocimiento afirmado
    time: Optional["TimeRef"] = None    # solo para eventos y períodos con nombre


class Argument(BaseModel):
    role: str                           # "sujeto", "objeto", "atributo" o un marcador
    entity: Optional[str] = None        # id del inventario
    literal: Optional[str] = None       # fragmento copiado de la unidad
    # exactamente uno de los dos campos tiene valor


class Statement(BaseModel):
    predicate_text: Optional[str]       # como aparece en la unidad
    predicate: str                      # predicado normalizado
    args: list[Argument]
    time: "TimeRef"                     # igual que en la primera versión
    confidence: float                   # igual que en la primera versión
    notes: Optional[str] = None


class UnitResult(BaseModel):
    unit: int
    has_statements: bool
    statements: list[Statement]


class InventoryResponse(BaseModel):     # respuesta del paso 1
    entities: list[EntityEntry]


class StatementsResponse(BaseModel):    # respuesta del paso 2
    new_entities: list[EntityEntry]     # entidades que el inventario omitió
    units: list[UnitResult]
```

Tres decisiones de forma importan para los modelos de menor costo, que cumplen peor las estructuras complejas.

- La estructura es plana. Una afirmación no contiene a otra.
- Un argumento tiene dos campos opcionales (`entity` y `literal`) en lugar de una unión con discriminador.
- Varios valores con un mismo rol se escriben como varios argumentos con ese rol. No hay listas dentro de un argumento. El orden de los argumentos sigue el del texto y no tiene significado.

El archivo que se guarda por documento agrega, como en la primera versión, lo que calcula Python. Contiene las unidades con sus posiciones, la procedencia de cada afirmación, las anomalías y los metadatos de la ejecución, que ahora incluyen las llamadas de los dos pasos.

### 4.2 Ejemplo

Tres fragmentos del minisitio de Pedro Aguirre Cerda. Los números de unidad son ilustrativos y la salida está escrita a mano. No es la respuesta de un modelo.

- Unidad 4, presentación. «logró titularse como profesor de castellano y filosofía en la Universidad de Chile en 1900 y de abogado de la misma casa de estudios, cuatro años más tarde»
- Unidad 20, presentación. «la revista Topaze lo convirtió en 'Don Tinto'»
- Unidad 31, cronología. «1924. Es nombrado ministro del Interior por el Presidente Arturo Alessandri Palma»

```json
{
  "entities": [
    {"id": "e1", "name": "Pedro Aguirre Cerda", "type": "persona",
     "forms": ["Pedro Aguirre Cerda"]},
    {"id": "e2", "name": "Universidad de Chile", "type": "organización",
     "forms": ["Universidad de Chile", "la misma casa de estudios"]},
    {"id": "e3", "name": "revista Topaze", "type": "obra",
     "forms": ["la revista Topaze"]},
    {"id": "e4", "name": "Arturo Alessandri Palma", "type": "persona",
     "forms": ["Arturo Alessandri Palma"]},
    {"id": "e5", "name": "Ministro del Interior", "type": "cargo",
     "forms": ["ministro del Interior"]}
  ],
  "units": [
    {"unit": 4, "has_statements": true, "statements": [
      {"predicate_text": "logró titularse", "predicate": "titularse",
       "args": [
         {"role": "sujeto", "entity": "e1"},
         {"role": "como", "literal": "profesor de castellano y filosofía"},
         {"role": "en", "entity": "e2"}],
       "time": {"value": "1900", "expression": "en 1900"}},
      {"predicate_text": "logró titularse", "predicate": "titularse",
       "args": [
         {"role": "sujeto", "entity": "e1"},
         {"role": "de", "literal": "abogado"},
         {"role": "de", "entity": "e2"}],
       "time": {"value": "1904", "expression": "cuatro años más tarde"}}
    ]},
    {"unit": 20, "has_statements": true, "statements": [
      {"predicate_text": "convirtió", "predicate": "convertir",
       "args": [
         {"role": "sujeto", "entity": "e3"},
         {"role": "objeto", "entity": "e1"},
         {"role": "en", "literal": "Don Tinto"}],
       "time": {"value": "1938/1941", "expression": null}}
    ]},
    {"unit": 31, "has_statements": true, "statements": [
      {"predicate_text": "Es nombrado", "predicate": "nombrar",
       "args": [
         {"role": "sujeto", "entity": "e4"},
         {"role": "objeto", "entity": "e1"},
         {"role": "atributo", "entity": "e5"}],
       "time": {"value": "1924", "expression": "1924"}}
    ]}
  ]
}
```

El campo de tiempo aparece simplificado. La estructura real es la de la primera versión, con el valor normalizado, su tipo, la expresión original y la indicación de si es explícito o inferido. Se omitieron también la confianza y las notas.

El ejemplo muestra las propiedades centrales del diseño. El sujeto elidido de la unidad 4 y el pronombre de la unidad 20 se resuelven a `e1`. La pasiva de la unidad 31 se escribe en activa y su agente queda como sujeto. El título obtenido aparece una vez con `como` y otra con `de`, y `de` introduce además a la universidad, porque el marcador se copia y no se interpreta. El apodo y los títulos son literales y no entidades.

## 5. Reglas de extracción

Son la base de las instrucciones v3. Están redactadas para que se puedan trasladar a las instrucciones casi sin cambios. Las instrucciones v2 ya resuelven el tratamiento del tiempo y la definición de lo que vale la pena extraer, y eso se conserva.

### 5.1 Inventario

- **I1.** Entra al inventario lo que otro texto podría nombrar. Una prueba práctica es preguntarse si podría ser el título de un artículo. Entran las personas, las organizaciones, los lugares, las obras, los cargos con denominación propia y los eventos y períodos con nombre.
- **I2.** No entran las fechas, las cantidades, las valoraciones, las descripciones ni la nominalización de un hecho sin nombre propio. «El terremoto de Chillán» es un evento con nombre. «La fundación del partido» no lo es.
- **I3.** Cada entidad se declara una sola vez. Las expresiones con que el documento la nombra van en `forms`, copiadas tal como aparecen.
- **I4.** `name` es la forma más completa del nombre que está escrita en el documento. Lo que el modelo sepa de la entidad por fuera del texto va en `description` y no en el nombre.
- **I5.** `type` usa la enumeración de tipos de la primera versión.
- **I6.** Un aspecto, una parte o un período de otra entidad es una entrada propia solo si pasa la prueba de I1. «Gobierno de Pedro Aguirre Cerda» puede ser una entrada, porque es un período con nombre. «Figura de Pedro Aguirre Cerda» no.
- **I7.** En caso de duda, no entra. Lo que queda fuera del inventario todavía puede aparecer como literal.

### 5.2 Afirmaciones

- **A1.** Se escribe una afirmación por cada hecho que la unidad establece. Una unidad puede afirmar varios hechos o ninguno.
- **A2.** Los participantes coordinados que comparten todo lo demás van en una misma afirmación, con el rol repetido. Si el texto les asigna fechas u otros participantes distintos, van en afirmaciones separadas.
- **A3.** No se afirma lo que el texto solo presenta como propuesto, promovido, intentado o prometido. El verbo o el sustantivo que lo indica se conserva en el predicado.
- **A4.** Las valoraciones, las metáforas y los recursos retóricos no se extraen, igual que en la primera versión.
- **A5.** Cada afirmación cita una sola unidad, que es la que contiene el predicado. El resto del documento sirve para resolver referencias, y lo que se resuelve así se anota en `notes`.

### 5.3 Predicado

- **P1.** `predicate_text` copia la expresión verbal tal como aparece en la unidad. Queda vacío si la unidad no tiene verbo, como ocurre en algunas entradas de cronología.
- **P2.** `predicate` es el predicado normalizado. Se escribe en infinitivo, en voz activa, en minúsculas y sin el marcador que introduce a un argumento.
- **P3.** Una pasiva se escribe como su activa. «Es nombrado» y «fue nombrado por» se escriben `nombrar`. Lo mismo vale para la pasiva con «se», de modo que «se creó la corporación» se escribe `crear`.
- **P4.** El «se» de un verbo pronominal se conserva, como en `titularse`, `casarse` o `trasladarse`.
- **P5.** Se normaliza la forma y no el léxico. No se reemplaza una palabra por un sinónimo. Agrupar sinónimos es tarea de la canonicalización.
- **P6.** Un auxiliar que no cambia lo afirmado se omite, y «logró titularse» se escribe `titularse`. Un verbo que sí lo cambia se conserva, como `intentar`, `prometer`, `proponer` o `promover`.
- **P7.** Cuando se aplica la fila 4 de la tabla de la sección 5.5, el sustantivo pasa al predicado normalizado junto con lo que lo une al verbo, como en `rivalizar por el liderazgo`, `promover el otorgamiento` o `ser profesor`.

### 5.4 Roles

Los roles `sujeto` y `objeto` se deciden sobre la lectura en voz activa del hecho.

| Situación | Rol |
|---|---|
| Quien realiza el hecho. Si nadie lo realiza, aquel de quien se predica | `sujeto` |
| Aquello sobre lo que el hecho recae directamente | `objeto` |
| Argumento que el texto introduce con una preposición o una partícula | Ese marcador, copiado de la unidad |
| Argumento sin marcador que no es sujeto ni objeto | `atributo` |

- **R1.** El agente de una pasiva es el `sujeto`, y su «por» no se copia. Una pasiva sin agente no tiene sujeto.
- **R2.** La «a» que acompaña a un objeto directo de persona no es un marcador. En «nombró a Pedro Aguirre Cerda ministro», la persona es el `objeto`. La «a» de un destinatario sí es un marcador, como en «otorgó el premio a Gabriela Mistral».
- **R3.** El marcador se escribe en minúsculas y con las contracciones deshechas, de modo que «al» es `a` y «del» es `de`. Una locución se copia completa, como `junto a`, `a través de` o `en contra de`.
- **R4.** Un rol puede repetirse dentro de una afirmación. Ocurre con valores coordinados y también cuando un mismo marcador introduce cosas distintas, como en «de abogado de la misma casa de estudios».
- **R5.** El marcador no se interpreta. No se traduce a lugar, causa o instrumento. Su significado se describe después, por predicado canónico (sección 9.4).
- **R6.** Un marcador elidido por coordinación se repite. En «embajador en Francia y Portugal», ambos países llevan `en`.

La razón para usar el marcador es que el modelo lo copia en lugar de elegirlo de un inventario. Siempre dispone de una salida válida y lo que escribe se puede comprobar contra el texto. Un inventario cerrado de roles semánticos repetiría el defecto de las instrucciones v1, que dejaban al modelo sin salida cuando ninguna opción calzaba.

### 5.5 Valores

Para decidir cómo se escribe cada expresión que participa en un hecho se recorren estas preguntas en orden.

| Orden | Pregunta | Resultado |
|---|---|---|
| 1 | ¿Es una expresión de tiempo? | Va al campo de tiempo y no es un argumento. La excepción son los eventos y períodos del inventario |
| 2 | ¿Es una entidad del inventario? | Argumento con el identificador de la entidad |
| 3 | ¿Es una oración subordinada con lo que alguien dijo, propuso o decidió? | Literal, sin la conjunción |
| 4 | ¿Es un grupo nominal que no es una entidad pero contiene a una? | El sustantivo principal pasa al predicado normalizado y cada complemento queda como argumento con su propio marcador |
| 5 | Ninguna de las anteriores | Literal, copiado de la unidad |

- **V1.** Un literal es un fragmento continuo copiado de la unidad citada, sin comillas.
- **V2.** En caso de duda entre entidad y literal se prefiere el literal. Un literal que debió ser entidad pierde un vínculo. Una descripción convertida en nodo es un candidato permanente para fusiones erróneas.
- **V3.** Un literal nunca se convierte en nodo ni se alinea.
- **V4.** La fila 4 se aplica igual después de un verbo copulativo. «Fue profesor en el Instituto Nacional» se escribe `ser profesor {sujeto: …, en: Instituto Nacional}`. Si la expresión que sigue al verbo no contiene ninguna entidad, es un literal con rol `atributo`.
- **V5.** Un cargo es una entidad cuando el texto lo nombra con su denominación y la expresión no contiene a otra entidad del inventario, como «ministro del Interior». Cuando la contiene, como «embajador en Francia», se aplica la fila 4. Cuando es una ocupación genérica, como «abogado» o «profesor de castellano», es un literal. Esta frontera es la decisión más delicada del diseño (sección 14).

### 5.6 Tiempo

- **T1.** El tratamiento del tiempo es el de las instrucciones v2. Cada afirmación lleva su valor normalizado, su tipo, la expresión original y la indicación de si es explícito o inferido.
- **T2.** El tiempo es una propiedad de la afirmación. Una fecha nunca es un argumento ni una entidad.
- **T3.** Un evento o un período con nombre es una entidad y puede llevar su propio intervalo en el inventario.

## 6. Casos de referencia

Provienen de los documentos del piloto y del análisis del informe. Sirven como pruebas de la estructura, de las comprobaciones y de la función que escribe la notación compacta, y como lista de revisión al leer las primeras salidas reales. No sirven como ejemplos dentro de las instrucciones, por la regla de la sección 0. PAC es Pedro Aguirre Cerda y GGV, Gabriel González Videla.

| N.º | Fragmento | Escritura esperada | Reglas |
|---|---|---|---|
| 1 | «1924. Es nombrado ministro del Interior por el Presidente Arturo Alessandri Palma» | `nombrar {sujeto: Arturo Alessandri Palma, objeto: PAC, atributo: Ministro del Interior}`, 1924 | P3, R1, V5 |
| 2 | La entrada de 1918 de la misma cronología, con la misma construcción | `nombrar {sujeto: Juan Luis Sanfuentes, objeto: PAC, atributo: Ministro de Justicia e Instrucción Pública}`, 1918 | Igual que el caso 1. Ambas deben coincidir en predicado y roles |
| 3 | «logró titularse como profesor de castellano y filosofía en la Universidad de Chile en 1900 y de abogado de la misma casa de estudios, cuatro años más tarde» | `titularse {sujeto: PAC, como: "profesor de castellano y filosofía", en: Universidad de Chile}`, 1900, y `titularse {sujeto: PAC, de: "abogado", de: Universidad de Chile}`, 1904 | A2, P6, R4, V5 |
| 4 | «la revista Topaze lo convirtió en 'Don Tinto'» | `convertir {sujeto: revista Topaze, objeto: PAC, en: "Don Tinto"}`, 1938/1941 | V1 |
| 5 | «En 1939 promovió el otorgamiento del Premio Nobel de Literatura a Gabriela Mistral» | `promover el otorgamiento {sujeto: PAC, de: Premio Nobel de Literatura, a: Gabriela Mistral}`, 1939 | A3, P7, fila 4 |
| 6 | «haber propuesto en su libro El Problema Agrario (1929) que el Estado debía redistribuir las tierras improductivas» | `proponer {sujeto: PAC, objeto: "el Estado debía redistribuir las tierras improductivas", en: El Problema Agrario}`, 1929 | A3, fila 3 |
| 7 | «fue profesor de Educación Cívica, Castellano y Filosofía en la Escuela de Suboficiales del Ejército, en el Liceo Barros Borgoño y en el Instituto Nacional» | `ser profesor` con `sujeto: PAC`, tres argumentos `de` con literales y tres argumentos `en` con entidades, 1904/1906 | A2, V4 |
| 8 | «rivalizó con Juan Antonio Ríos por el liderazgo del Partido Radical» | `rivalizar por el liderazgo {sujeto: GGV, con: Juan Antonio Ríos, de: Partido Radical}`, 1939/1940 | P7, fila 4 |
| 9 | «fue nombrado embajador en Francia (1939) y Portugal (1940)» | `nombrar embajador {objeto: GGV, en: Francia}`, 1939, y `nombrar embajador {objeto: GGV, en: Portugal}`, 1940 | A2, R1, R6, V5. Por validar en el piloto |
| 10 | «Antonio Fernández era apodado Fernandito» | `apodar {objeto: Antonio Fernández, atributo: "Fernandito"}` | R1, V2 |
| 11 | «se remonta a fines del siglo XIX» | Una afirmación con sujeto y sin más argumentos. La expresión temporal va al campo de tiempo | Fila 1, T2 |

Hay también resultados que no deben aparecer. Son los defectos de la primera versión, y conviene tenerlos como pruebas negativas sobre las salidas del piloto.

- Ninguna entrada del inventario como «figura de Pedro Aguirre Cerda», «activa función social desplegada por Juanita Aguirre Luco» o «nueva Junta de Gobierno presidida por Carlos Dávila».
- Ninguna entrada como «la de mayor cobertura», «viñas» o «espacios orientados a la ocupación del tiempo libre de hombres, mujeres y niños».
- «Gobierno de Pedro Aguirre Cerda» y «administración de Pedro Aguirre Cerda» en una sola entrada, con ambas formas.
- Ninguna afirmación cuyo predicado normalizado sea solo un conector o termine en un marcador.
- La presentación fecha la asunción de Pedro Aguirre Cerda el 24 de diciembre de 1938 y la cronología, el 25. Deben quedar dos afirmaciones, cada una con su unidad y su fecha.

## 7. Procedimiento de extracción

La extracción de un documento se hace en dos pasos sobre las mismas unidades numeradas. Lo natural es construirla sobre el procedimiento de documento completo que ya existe y reutilizar su ejecución, sus trazas y su índice.

**Paso 1. Inventario.** Una llamada recibe el documento completo, con la presentación y la cronología numeradas de corrido, y devuelve las entidades. Python aplica las comprobaciones del inventario (sección 8.1).

**Paso 2. Afirmaciones.** Una o más llamadas reciben el documento numerado y el inventario, y devuelven un resultado por cada unidad, incluidas las que no afirman nada. El modelo puede declarar en `new_entities` una entidad que el inventario omitió. Python le asigna el identificador siguiente y le aplica las mismas comprobaciones.

Algunos detalles de implementación.

- **Documento.** Las unidades de la presentación y de la cronología se numeran de corrido. Cada unidad conserva la parte a la que pertenece y sus posiciones dentro de su propio texto, de modo que la procedencia se calcula como en la primera versión.
- **Fragmentos.** Para los documentos cortos basta una llamada en el paso 2. Para los largos, cada llamada recibe el documento completo y el inventario como contexto y responde solo por un rango de unidades. Un punto de partida razonable es una llamada para la presentación y otra para la cronología. El tamaño del rango es un parámetro que se ajusta en el piloto, porque un modelo extrae menos por unidad de texto cuando el bloque es más grande.
- **Caché.** Si el texto fijo de las instrucciones, el documento y el inventario van al principio del *prompt* y el rango de unidades al final, las llamadas de un mismo documento comparten prefijo y aprovechan la caché de la API.
- **Unidades omitidas.** Si falta el resultado de una unidad, se vuelve a consultar por ella.
- **Pasadas de revisión.** La pasada opcional en que se le pide al modelo buscar lo que omitió se conserva tal como está.
- **Fallos.** Las llamadas que fallan se registran junto con lo que el modelo alcanzó a devolver, igual que en la primera versión.
- **Instrucciones.** Hay dos textos, uno por paso, que comparten la definición de entidad. Conviene mantener la composición por partes que ya usan las instrucciones actuales. Sus ejemplos se escriben con textos ajenos al piloto y deben cubrir al menos una pasiva con agente, una pasiva sin agente, un verbo pronominal, un atributo, un literal con marcador, un sustantivo que rige a una entidad, una oración subordinada como contenido, participantes coordinados y una unidad sin afirmaciones.

Los procedimientos por unidad y secuencial quedan como parte de la primera versión. No es necesario adaptarlos.

## 8. Comprobaciones mecánicas

Todas se hacen en Python después de cada paso. Lo que no las cumple queda registrado como anomalía de la entrada o de la afirmación correspondiente. Los nombres de las anomalías son sugerencias.

Para comparar textos conviene una misma normalización en todas las comprobaciones, con forma Unicode NFC, sin distinguir mayúsculas, con los espacios colapsados y con las comillas unificadas.

### 8.1 Inventario

| Anomalía | Condición |
|---|---|
| `duplicate_id` | Dos entradas con el mismo identificador |
| `form_not_in_document` | Una forma no aparece escrita en el documento |
| `entity_not_in_document` | Ninguna forma de la entrada aparece en el documento |
| `duplicate_entity` | Dos entradas con el mismo nombre normalizado y el mismo tipo |
| `name_not_in_document` | El nombre no aparece escrito en el documento (regla I4) |

Conviene registrar además, como indicador y no como anomalía, las entradas cuyo nombre contiene el nombre de otra entrada. En la primera versión eran 59 de 303.

### 8.2 Afirmaciones

Las cuatro primeras son las que describe el informe en la sección 4.6.4.

| Anomalía | Condición |
|---|---|
| `unknown_entity_id` | Un argumento cita un identificador que no está en el inventario |
| `literal_not_in_unit` | Un literal no aparece en la unidad citada |
| `marker_not_in_unit` | Un marcador no aparece en la unidad citada. «al» y «del» cuentan como `a` y `de` |
| `no_anchor_in_unit` | La unidad no contiene ninguna forma de las entidades citadas, ni el predicado, ni un literal. Indica una afirmación atribuida a la unidad equivocada |
| `argument_shape` | Un argumento tiene entidad y literal a la vez, o ninguno de los dos |
| `no_entity_argument` | La afirmación no tiene ninguna entidad entre sus argumentos, por lo que no se conecta con nada en el grafo |
| `predicate_text_not_in_unit` | El predicado copiado no aparece en la unidad |
| `predicate_ends_with_marker` | El predicado normalizado termina en un marcador |
| `predicate_not_infinitive` | El predicado normalizado no empieza con un infinitivo |
| `same_entity_twice` | Una misma entidad es sujeto y objeto |
| `unit_missing`, `unit_duplicated`, `unit_out_of_range` | Problemas de cobertura de las unidades |

Las comprobaciones temporales de la primera versión se conservan. La comprobación de marcadores es por unidad y no por posición, porque un marcador puede estar elidido por coordinación (regla R6).

## 9. Cambios en la construcción del grafo

### 9.1 Modelo

Los nombres `HAS_PREDICATE`, `FROM` y `MENTIONED_IN` provienen de la figura del modelo en el informe original y hay que confirmarlos contra el código. Las propiedades son ilustrativas.

| Elemento | Qué cambia en la segunda versión |
|---|---|
| `(:Entity)` | Sin cambios de fondo. Nombre, tipo y *embedding* |
| `(:Source)` | Un nodo por documento, que ahora es el minisitio con sus dos partes |
| `(:Statement)` | Guarda el predicado copiado, el predicado normalizado, los argumentos literales, el tiempo, la unidad con sus posiciones y los datos de la ejecución |
| `(:Statement)-[:ARG {role, order}]->(:Entity)` | Reemplaza a `SUBJECT` y `OBJECT`. Una arista por cada argumento que es una entidad |
| `(:Statement)-[:HAS_PREDICATE]->(:Predicate)` | Sin cambios |
| `(:Statement)-[:FROM]->(:Source)` | Sin cambios |
| `(:Entity)-[:MENTIONED_IN]->(:Source)` | Guarda el nombre, las formas y la descripción de la entrada del inventario, y la decisión de alineación con su ruta, su similitud y su justificación |
| `(:Predicate)` | Agrega la descripción de sus roles |

Dos notas de implementación.

- El rol va como propiedad de una arista de tipo único (`ARG`). Usar un tipo de arista por rol crearía un conjunto abierto de tipos y complicaría las consultas.
- Neo4j no admite mapas como valor de una propiedad. Los argumentos literales se pueden guardar como dos listas paralelas (`literal_roles` y `literal_values`), junto con una copia completa de los argumentos en una cadena JSON (`args_json`) que conserve el orden original.

El identificador de una afirmación se sigue calculando a partir de la afirmación tal como fue extraída y de su posición en la fuente, y no de cómo se alineó. Para la segunda versión conviene calcularlo con los nombres de las entradas del inventario y no con sus identificadores locales, que pueden cambiar entre ejecuciones.

Las construcciones de la primera versión no necesitan migrarse a este modelo. Se conservan como instantáneas.

### 9.2 Alineación de entidades

La alineación deja de resolver cada mención y resuelve cada entrada del inventario, una sola vez por documento.

1. **Coincidencia exacta.** Si el nombre normalizado, con su tipo, ya fue resuelto, se reutiliza esa decisión. La clave es solo el nombre. Las formas nunca se usan como clave, porque incluyen variantes cortas o ambiguas.
2. **Candidatos.** Si no, se recuperan las cinco entidades más similares por *embedding*. Los candidatos de una entrada nunca incluyen entidades creadas por otra entrada del mismo documento, porque la identidad dentro del documento ya la decidió la extracción.
3. **Umbral.** Si la más similar está bajo 0,50, se crea una entidad nueva.
4. **Vetos.** Las reglas deterministas de la sección 10 descartan candidatos antes de consultar al juez.
5. **Juez.** Recibe de la entrada el nombre, el tipo, las formas, la descripción y las afirmaciones del documento en que participa, escritas en la notación compacta. Recibe lo equivalente de cada candidato.
6. **Registro.** La decisión se guarda en `MENTIONED_IN`.

Las decisiones se agrupan. Como las entidades de un documento se conocen de antemano, varias entradas se resuelven en una misma llamada al juez. Hay que validar que la respuesta traiga exactamente una decisión por entrada y que cada candidato elegido esté entre los ofrecidos. El tamaño del grupo es un parámetro, y su efecto sobre la calidad se mide en la evaluación.

Si dos entradas distintas de un mismo documento terminan resueltas a la misma entidad del grafo, se registra una anomalía. O el inventario duplicó una entidad o la alineación fusionó de más. Es la versión general de la anomalía de sujeto igual a objeto de la primera versión.

Los literales no se alinean.

Las limitaciones que el informe declara en la sección 5.3 se mantienen. El resultado depende del orden de carga, una fusión no se revisa después, la transitividad no se verifica y los homónimos exactos se fusionan sin consultar al juez.

Los umbrales se eligieron con los datos de la primera versión. Conviene revisar la distribución de similitudes con los datos nuevos antes de darlos por buenos.

### 9.3 Canonicalización de predicados

Trabaja sobre el predicado normalizado.

1. **Coincidencia exacta.** Si el predicado normalizado ya es miembro de un predicado canónico, se reutiliza sin llamar al juez. Con la normalización, los predicados que antes diferían solo en la voz, el tiempo verbal o la preposición final coinciden de esta forma.
2. **Candidatos y juez.** Si no, se recuperan candidatos por *embedding* del predicado normalizado, con el umbral de 0,55, y decide el juez. Junto a cada predicado recibe su **firma**, es decir, los roles con que aparece y los tipos de sus argumentos, además de ejemplos de afirmaciones. La firma reemplaza a los argumentos sueltos que veía en la primera versión.
3. **Respuestas.** Se conservan las tres (igual, ninguno, inverso). La respuesta de inverso queda para las conversas que difieren en el léxico, como «suceder a» y «preceder a». Las que diferían en la voz ya las resolvió la extracción.

Una firma tiene esta forma.

```text
titularse   sujeto→persona   como→literal   de→literal   en→organización   de→organización
```

### 9.4 Descripción de roles

Al redefinir un predicado canónico, el modelo propone su etiqueta y su definición, como hoy, y además describe sus roles a partir de las afirmaciones que lo usan. Esta descripción es la parte del esquema que se induce desde los datos, y es lo que una consulta o una interfaz usan para nombrar los argumentos. Se guarda en el nodo `Predicate`, por ejemplo como una cadena JSON.

```json
{
  "label": "titularse",
  "definition": "Obtener un título o grado en una institución.",
  "roles": [
    {"name": "titulado", "description": "quien obtiene el título",
     "expressed_by": [{"role": "sujeto", "type": "persona"}]},
    {"name": "título", "description": "título o grado obtenido",
     "expressed_by": [{"role": "como", "type": "literal"}, {"role": "de", "type": "literal"}]},
    {"name": "institución", "description": "institución que lo otorga",
     "expressed_by": [{"role": "en", "type": "organización"}, {"role": "de", "type": "organización"}]}
  ]
}
```

Cada rol descrito agrupa los pares de marcador y tipo de argumento que lo expresan. Conviene comprobar que todo par observado en las afirmaciones del predicado esté cubierto por algún rol, y registrar los que no.

## 10. Correcciones al alineador

No dependen de la estructura de la extracción y se pueden implementar y probar antes, sobre las extracciones de la primera versión. El informe las describe como hechas en la sección 5.7.

1. **Reglas deterministas de veto.** Descartan un candidato antes de consultar al juez en tres casos. Los dos nombres difieren en un número. Sus tipos son incompatibles. Uno es complemento del otro, como «gobierno de Juan Antonio Ríos» y «Juan Antonio Ríos». La tabla de tipos incompatibles debe ser conservadora.
2. **Instrucciones explícitas para el juez** sobre lo que no es la misma entidad. Cubren los dos patrones de error observados en `build-02`. El primero es fusionar una entidad con algo que trata sobre ella, como una persona con su gobierno o con la junta que presidió. El segundo es fusionar dos entidades hermanas que difieren en un término, como la medalla de bronce y la de plata.
3. **Fallo de una llamada al juez.** Se registra y la carga continúa. Lo conservador es crear una entidad nueva, dejar la ruta marcada y poder reintentar esas decisiones después.
4. **Deriva del *embedding* de los predicados canónicos.** Al redefinir un predicado canónico, su *embedding* se reemplazaba por el de la nueva etiqueta, que es más amplia, y eso atraía miembros cada vez más lejanos. El informe dice que ahora se calcula a partir de los *embeddings* de sus miembros y que no cambia al redefinir la etiqueta. La forma más simple de cumplirlo es el promedio de los miembros. Una alternativa es indexar los miembros y buscar por el miembro más cercano. Si se implementa otra solución, hay que ajustar el texto del informe.

Para separar efectos conviene construir en este orden. El costo de alineación de cada construcción del piloto fue menor que un dólar.

| Construcción | Extracción | Alineador | Juez | Qué permite medir |
|---|---|---|---|---|
| `build-01` (existe) | Primera versión | Inicial | gpt-5.4 | Línea base |
| `build-02` (existe) | Primera versión | Con correcciones | gpt-5.4-mini | Línea base |
| Nueva | Primera versión | El de `build-02` | gpt-5.4 | El efecto del juez, que en `build-02` cambió junto con el alineador |
| Nueva | Primera versión | Con las cuatro correcciones | El que se elija | El efecto de las correcciones |
| Nueva | Segunda versión | Con las cuatro correcciones y la integración de la sección 9 | El mismo | El efecto de la estructura de la extracción |

## 11. Del texto al grafo

Esta sección muestra cómo queda en el grafo el ejemplo de la sección 4.2.

### 11.1 Qué forma tiene

Cada afirmación es una estrella pequeña. En el centro está el nodo de la afirmación, y de él sale una arista hacia cada entidad que participa, con su rol. Los literales, el tiempo y la oración de origen quedan dentro del nodo central. Las estrellas se unen entre sí porque comparten entidades. Pedro Aguirre Cerda es un solo nodo al que llegan las cuatro afirmaciones del ejemplo, y por eso su vecindario es su biografía.

```mermaid
flowchart LR
  PAC(["Pedro Aguirre Cerda · persona"])
  UCH(["Universidad de Chile · organización"])
  TOP(["revista Topaze · obra"])
  AAP(["Arturo Alessandri Palma · persona"])
  MIN(["Ministro del Interior · cargo"])
  S1["titularse · 1900<br/>como «profesor de castellano y filosofía»"]
  S2["titularse · 1904<br/>de «abogado»"]
  S3["convertir · 1938/1941<br/>en «Don Tinto»"]
  S4["nombrar · 1924"]
  S1 -->|sujeto| PAC
  S1 -->|en| UCH
  S2 -->|sujeto| PAC
  S2 -->|de| UCH
  S3 -->|sujeto| TOP
  S3 -->|objeto| PAC
  S4 -->|sujeto| AAP
  S4 -->|objeto| PAC
  S4 -->|atributo| MIN
```

Los rectángulos son afirmaciones y los nodos redondeados, entidades. El diagrama omite dos aristas que tiene cada afirmación. Una va a su predicado canónico, de modo que las dos afirmaciones de `titularse` comparten un mismo nodo `Predicate`. La otra va al documento de origen. Omite también la arista `MENTIONED_IN` de cada entidad hacia el documento.

Para ir de una persona a otra se pasa por una afirmación. Entre Arturo Alessandri Palma y Pedro Aguirre Cerda hay dos saltos, y el nodo intermedio dice qué los relaciona, cuándo, en calidad de qué y según qué oración.

Al dibujar el grafo conviene simplificar. Una afirmación con dos entidades se puede mostrar como una arista directa con el predicado como etiqueta. Las que tienen tres o más se muestran como un nodo pequeño con sus aristas.

### 11.2 Nodos y aristas

| Nodo `Statement` | Predicado canónico | Literales | Tiempo | Aristas `ARG` |
|---|---|---|---|---|
| S1 | titularse | como «profesor de castellano y filosofía» | 1900 | sujeto a Pedro Aguirre Cerda, en a Universidad de Chile |
| S2 | titularse | de «abogado» | 1904 | sujeto a Pedro Aguirre Cerda, de a Universidad de Chile |
| S3 | convertir | en «Don Tinto» | 1938/1941 | sujeto a revista Topaze, objeto a Pedro Aguirre Cerda |
| S4 | nombrar | ninguno | 1924 | sujeto a Arturo Alessandri Palma, objeto a Pedro Aguirre Cerda, atributo a Ministro del Interior |

### 11.3 Consultas

Los nombres de las propiedades son ilustrativos.

```cypher
// Línea de tiempo de una entidad, con su rol en cada afirmación
MATCH (e:Entity {name: 'Pedro Aguirre Cerda'})<-[a:ARG]-(s:Statement)-[:HAS_PREDICATE]->(p:Predicate)
RETURN s.time_start AS desde, p.label AS predicado, a.role AS rol, s.unit_text AS oracion
ORDER BY desde;
```

```cypher
// Consulta por rol: quién nombró a quién y en qué cargo
MATCH (s:Statement)-[:HAS_PREDICATE]->(:Predicate {label: 'nombrar'})
OPTIONAL MATCH (s)-[:ARG {role: 'sujeto'}]->(quien:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'objeto'}]->(nombrado:Entity)
OPTIONAL MATCH (s)-[:ARG {role: 'atributo'}]->(cargo:Entity)
RETURN s.time_start AS fecha, quien.name, nombrado.name, cargo.name
ORDER BY fecha;
```

```cypher
// Todo lo que el grafo afirma sobre dos entidades a la vez
MATCH (a:Entity {name: 'Pedro Aguirre Cerda'})<-[:ARG]-(s:Statement)-[:ARG]->(b:Entity {name: 'Universidad de Chile'})
MATCH (s)-[:HAS_PREDICATE]->(p:Predicate)
RETURN p.label, s.literal_roles, s.literal_values, s.time_value, s.unit_text;
```

```cypher
// De una afirmación a su oración y a su minisitio
MATCH (s:Statement {id: $id})-[:FROM]->(src:Source)
RETURN s.unit_text, s.char_start, s.char_end, src.url;
```

```cypher
// Versiones de un mismo hecho: mismo predicado canónico y al menos dos participantes con el mismo rol
MATCH (s1:Statement)-[:HAS_PREDICATE]->(p:Predicate)<-[:HAS_PREDICATE]-(s2:Statement)
WHERE s1.id < s2.id
MATCH (s1)-[a1:ARG]->(e:Entity)<-[a2:ARG]-(s2)
WHERE a1.role = a2.role
WITH p, s1, s2, count(DISTINCT e) AS compartidos
WHERE compartidos >= 2
RETURN p.label, s1.time_value, s2.time_value, s1.unit_text, s2.unit_text;
```

```cypher
// Vista simplificada para dibujar: una fila por cada par de entidades de una misma afirmación
MATCH (a:Entity)<-[ra:ARG]-(s:Statement)-[rb:ARG]->(b:Entity)
WHERE ra.role = 'sujeto' AND rb.role <> 'sujeto'
MATCH (s)-[:HAS_PREDICATE]->(p:Predicate)
RETURN a.name, p.label, rb.role, b.name, s.time_value;
```

La consulta por rol funciona directamente con los tres roles reservados. Para los marcadores hay que pasar por la descripción de roles del predicado canónico. Preguntar por la institución donde alguien se tituló equivale a pedir los argumentos `en` o `de` de tipo organización del predicado `titularse`.

## 12. Piloto y criterios de aceptación

El piloto usa los mismos textos que `build-01`, que son los minisitios de Pedro Aguirre Cerda, Gabriel González Videla y Juan Antonio Ríos, con su presentación y su cronología, y la presentación de *El boxeo en Chile*. Usa también el mismo modelo de extracción, gpt-5.4, para que la comparación mida la estructura y no el modelo.

Qué se mide.

- Los indicadores de la tabla de la sección 3, con una herramienta versionada que calcule con el mismo código los de ambas versiones.
- La tasa de cada anomalía de la sección 8.
- La **consistencia de la voz**. Los casos 1 y 2 de la sección 6 deben coincidir en predicado y roles, y lo mismo se revisa en una muestra de pasivas.
- La **separación entre entidades y literales**, con una revisión manual de una muestra de entradas del inventario y de literales.
- La **asignación de marcadores**, con la tasa de `marker_not_in_unit` y una muestra revisada a mano.
- La **completitud** de los hechos con más de dos participantes. El conteo manual del informe identificó 15 unidades de este tipo en el minisitio de Pedro Aguirre Cerda. Hay que revisar una por una si el hecho queda completo en una sola afirmación. Las que tienen otro hecho como contenido quedan con ese contenido como literal.
- El **trabajo de la descripción de roles**, es decir, cuántos predicados canónicos necesitan corrección manual.
- El **costo** por documento de cada paso, en *tokens* de entrada y de salida, y su proyección a 991 minisitios.
- La **estabilidad**, repitiendo la extracción de un documento y comparando ambos resultados.

El número de afirmaciones no es comparable con el de tripletas, porque una afirmación puede corresponder a varias tripletas. La cobertura se compara por unidades con al menos una afirmación y por entidades que participan.

Como criterios de aceptación se proponen los siguientes, a confirmar con el autor.

- Los casos de referencia de la sección 6 se obtienen de forma estable, salvo el caso 9, que se usa para decidir la regla.
- Ninguna de las pruebas negativas de la sección 6 aparece en las salidas.
- No hay predicados normalizados que terminen en un marcador ni afirmaciones cuyo predicado sea solo un conector.
- Las unidades cubiertas no bajan respecto de `build-01`.
- La tasa de anomalías de literales, marcadores y anclaje es baja, y sus casos se explican al revisarlos.

## 13. Orden de trabajo sugerido

1. **Reconocer el repositorio.** Ubicar el esquema de salida, las instrucciones v1 y v2, los tres procedimientos, las comprobaciones, el índice de ejecuciones, el cargador, el alineador, la canonicalización, la redefinición y las herramientas de exportación. Completar la sección 1 con lo encontrado y reportar las diferencias.
2. **Indicadores versionados.** Una herramienta que calcule los indicadores de la sección 3 desde los archivos de extracción y los registros de construcción, y que reproduzca los valores de la línea base. Resuelve además un pendiente del informe.
3. **Esquema nuevo y comprobaciones**, con pruebas unitarias escritas a partir de los casos de referencia.
4. **Instrucciones v3 y los dos pasos**, como un procedimiento nuevo.
5. **Un documento.** Extraer el minisitio de Pedro Aguirre Cerda, revisar la salida a mano contra la sección 6 y ajustar las instrucciones.
6. **Piloto de extracción.** Los cuatro minisitios, los indicadores y la comparación con la línea base.
7. **Correcciones al alineador**, con las construcciones intermedias de la tabla de la sección 10. Este paso no depende de los anteriores y se puede adelantar.
8. **Cargador e integración de la segunda versión** (sección 9).
9. **Construcción con la segunda versión**, su instantánea y la revisión manual de las decisiones del juez con el mismo criterio que en `build-02`.
10. **Actualizar el informe** (sección 15).

## 14. Decisiones abiertas

El informe presenta el diseño como cerrado y menciona las tres primeras como límites conocidos (sección 4.6.3). El piloto es el lugar para resolverlas.

1. **La frontera entre predicado, entidad y literal.** Es la regla V5 y la fila 4 de la sección 5.5. Con la regla actual, «nombrado ministro del Interior» y «nombrado embajador en Francia» producen dos predicados distintos (`nombrar` y `nombrar embajador`), que la canonicalización no puede fusionar sin perder el cargo. Una alternativa es dejar el sustantivo como literal con rol `atributo` y subir sus complementos a argumentos de la afirmación. Tiene un costo, porque un complemento que depende del sustantivo queda como si dependiera del verbo. En «promovió el otorgamiento del premio a Gabriela Mistral» se podría leer que la promovida es ella. Hay que mirar con datos reales cuál de las dos formas es más estable y qué tan a menudo ocurre el caso.
2. **El marcador no identifica el papel.** Una consulta por rol depende de la descripción de roles de cada predicado canónico. Hay que medir cuánto trabajo manual exige esa descripción.
3. **Sentidos distintos bajo un mismo predicado normalizado.** «Contar» y «contar con» quedan como `contar` y solo se diferencian por sus roles. Si el piloto muestra que ocurre a menudo, la clave de la coincidencia exacta puede incluir la firma.
4. **Nombres completados y formas descriptivas.** La regla I4 pide que el nombre esté escrito en el documento. La primera versión producía nombres como «Partido Radical de Chile» o «Ministro del Interior de Chile», que el texto no contiene. Hay que revisar qué pedían las instrucciones v2 y decidir. Por otra parte, `forms` admite referencias descriptivas como «la misma casa de estudios», que ayudan a las comprobaciones pero no sirven como alias de búsqueda. Puede convenir separarlas en dos listas.
5. **Qué texto se convierte en *embedding* para las entidades.** Usar solo el nombre mantiene comparables los umbrales. Agregar la descripción puede mejorar los candidatos y cambia las similitudes.
6. **Tamaño de los grupos** en las decisiones agrupadas del juez y su efecto sobre la calidad.
7. **Semántica de los intervalos de tiempo.** Falta precisar el formato de los valores, los períodos abiertos, las expresiones como «fines del siglo XIX» y si un intervalo indica que el hecho dura todo el período u ocurre en algún momento dentro de él. Es un pendiente del informe en la sección 3.5.
8. **Negación y modalidad** en el predicado normalizado. Conviene mantener lo que ya hagan las instrucciones v2.
9. **Afirmaciones sin ninguna entidad.** Se registran como anomalía. Hay que decidir si se cargan al grafo.
10. **Modelo para el corpus completo.** El informe afirma que la ejecución completa usa modelos de pesos abiertos a través de un proveedor compatible con la API de OpenAI. La prueba con modelos locales pequeños mostró que no cumplen la estructura. Antes de escalar hay que medir en el piloto el cumplimiento del modelo que se elija.

Dos casos quedan fuera de la estructura por decisión de diseño y el informe los declara como trabajo futuro. La causa o la finalidad entre dos hechos solo se representa si uno de ellos es un evento con nombre. Dos afirmaciones de un mismo hecho hechas por oraciones distintas no se fusionan, y se reconocen al consultar.

## 15. Relación con el informe

Los capítulos del informe están en `intro.tex`, `estado_arte.tex`, `diseno.tex`, `extraccion.tex` y `construccion.tex`. Todo pasaje que describe como hecho algo que no está implementado tiene encima un comentario `% REVISAR (no implementado)`. Los demás comentarios `% REVISAR` piden un dato o una decisión. Las notas visibles usan `\pendiente{...}`.

### 15.1 Pasajes que suponen la implementación

| Archivo | Pasaje | Qué hacer cuando exista |
|---|---|---|
| `intro.tex` | Nota de lectura al inicio del capítulo 1 | Borrarla |
| `intro.tex` | Sección 1.4, Solución propuesta | Confirmar que describe lo construido |
| `resumen.tex` | Resumen completo | Agregar los resultados de la evaluación |
| `diseno.tex` | Sección 3.1 y figura 3.1 | Confirmar |
| `diseno.tex` | Sección 3.4 y figura 3.2 | Reemplazar la figura, escrita a mano, por una salida real |
| `diseno.tex` | Sección 3.6 y figura 3.3 | Confirmar los nombres de aristas y propiedades contra el código |
| `diseno.tex` | Secciones 3.6.1, 3.7 y 3.8, donde aparecen la descripción de roles y las consultas por rol | Confirmar |
| `extraccion.tex` | Sección 4.3.4, ejecución sobre el corpus completo | Indicar el modelo de extracción y el juez elegidos, y por qué |
| `extraccion.tex` | Sección 4.6 completa, figura 4.1 y tabla 4.4 | Reemplazar los ejemplos escritos a mano por salidas reales y ajustar las reglas que hayan cambiado |
| `construccion.tex` | Sección 5.7 | Ajustar la cuarta corrección a la solución implementada |
| `construccion.tex` | Sección 5.8 | Confirmar, y agregar a la tabla 5.1 las construcciones nuevas |

Si una regla cambia durante la implementación, hay que cambiarla en este documento y en las secciones 3.4 y 4.6 del informe.

Las notas visibles que quedan en el informe piden describir la recolección del corpus completo (sección 4.1), incluir las instrucciones en un anexo (sección 4.3.2), indicar los modelos usados en el corpus completo (sección 4.3.4), agregar las construcciones nuevas a la tabla 5.1 (sección 5.8) y redactar los capítulos 6, 7 y 8.

### 15.2 Datos que el informe pide confirmar desde el repositorio

- Cómo y en qué fecha se obtuvo el conteo de 991 minisitios (sección 4.1).
- Qué procedimiento y qué versión de las instrucciones produjeron las extracciones de `build-01` (sección 4.3.3). El argumento de la sección 4.4 depende de ese dato.
- Si los «cinco artículos» del costo del procedimiento por unidad eran cinco documentos (sección 4.3.3).
- La columna «sin anclaje» de los modelos locales, medida sobre nueve documentos y no sobre los siete del resto de la tabla (tabla 4.2).
- La conciliación entre 303 y 305 nombres de entidad distintos (sección 4.4).
- El conteo manual de 15 de 36 unidades, hecho sobre un solo minisitio (sección 4.4.1).
- Cuántas fusiones se revisaron para catalogar las 21 erróneas (sección 4.4.4).
- En cuál de las dos construcciones se fusionaron «apoyó» y «recibir apoyo de» (sección 4.4.4).
- Las cifras de la carga sin alineación, para agregarlas a la tabla 5.1 (sección 5.2).
- Cómo se eligieron los umbrales de 0,50 y 0,55 (sección 5.3).
- Si el juez más económico de `build-02` se eligió por el costo a escala del corpus (sección 5.6).
- El formato de los valores temporales y su conversión a intervalos (sección 3.5).
- El alcance de la interfaz de consulta (sección 3.8).
- La licencia con que se publica el grafo, que incluye oraciones de una fuente con licencia CC BY-SA 3.0 (sección 4.1).
