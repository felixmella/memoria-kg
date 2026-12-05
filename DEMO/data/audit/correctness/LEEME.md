# Revisión de correctitud

La revisión de correctitud del informe (sección 7.7 y anexo D): las afirmaciones que cuatro
versiones del proceso extrajeron de 200 unidades de la muestra de evaluación (92 oraciones de
presentaciones y 108 entradas de cronologías, de 90 minisitios), juzgadas contra su fuente por el
autor y Claude Opus 5.5, con los mismos criterios.

| Versión | Qué es |
|---|---|
| corpus-v3-01 | DeepSeek V4.1 Flash con las instrucciones v3 (la primera ejecución sobre el corpus) |
| Referencia | DeepSeek V4.1 Flash con las instrucciones finales |
| Grafo final | GLM-5.3-Flash con las instrucciones finales (`corpus-final`) |
| Tripletas | GLM-5.3-Flash con el método de tripletas (`corpus-final-triples`) |

## Archivos

- `revision_final.xlsx`: las 200 unidades, con las afirmaciones de cada versión y todos los
  juicios.
- `calcular.py`: calcula el resultado a partir de la planilla (`python calcular.py`, desde esta
  carpeta).

En la planilla, cada unidad tiene una fila con su minisitio, su parte, su texto y si afirma algún
hecho en que participa una entidad (`afirma hechos` o `no afirma hechos`). Debajo, cada versión
tiene una fila con su completitud (`completa` o `incompleta`) y una fila por afirmación, con su
número, su texto, su tiempo y su juicio (`correcta`, `error menor` o `incorrecta`).

## Qué se juzgó

- **Cada afirmación** que llega al grafo: `correcta` si la unidad la afirma, con sus participantes
  en su rol y con su tiempo; `error menor` si el hecho es correcto pero un rol o el tiempo está mal,
  o falta un tiempo que el texto da; `incorrecta` si la unidad no la afirma.
- **Cada versión**, si la unidad afirma hechos: `completa` si cada hecho de la unidad está en una
  sola afirmación con todos sus participantes; `incompleta` si falta un hecho o un participante, o
  si un hecho quedó repartido en afirmaciones que ya no dicen cómo se relacionan sus participantes.

Cada versión se juzga con sus propias convenciones. Una entidad dentro de un literal cuenta como
presente; un participante implícito («allí», el autor de las obras del minisitio), un complemento
como el motivo de un premio y una relación entre dos participantes, como un parentesco, son parte
del hecho; una descripción en aposición no se exige. Una afirmación incorrecta no cuenta para la
completitud, y una con un error menor, sí.

## Cómo se hizo

El autor revisó a ciegas las primeras 50 unidades, en las cuatro versiones. En las otras 150, dos
revisiones de Claude juzgaron la completitud del grafo final y de las tripletas, y el autor revisó
a mano las 80 unidades en que alguna veía una diferencia o en que no coincidían, más 20 de control
(coincidió en 19). Claude juzgó además las afirmaciones de las cuatro versiones y la completitud de
corpus-v3-01 y de la referencia. Por último se aplicaron unos mismos criterios a las 200 unidades;
la planilla tiene los juicios finales.

## Resultado

200 unidades, 184 de ellas afirman hechos; 1191 afirmaciones.

| | corpus-v3-01 | Referencia | Grafo final | Tripletas |
|---|---|---|---|---|
| Afirmaciones revisadas | 247 | 257 | 282 | 405 |
| correctas | 219 (89 %) | 236 (92 %) | 266 (94 %) | 371 (92 %) |
| con un error menor | 23 (9 %) | 16 (6 %) | 8 (3 %) | 23 (6 %) |
| incorrectas | 5 (2 %) | 5 (2 %) | 8 (3 %) | 11 (3 %) |
| Unidades completas, de 184 | 105 (57 %) | 111 (60 %) | 128 (70 %) | 114 (62 %) |
| cronología, de 107 | 73 | 75 | 82 | 71 |
| presentación, de 77 | 32 | 36 | 46 | 43 |
| Unidades sin afirmaciones en el grafo | 16 | 14 | 5 | 2 |

Unidades que solo una de dos versiones deja completas:

| Comparación | Solo la primera | Solo la segunda |
|---|---|---|
| corpus-v3-01 frente a Referencia | 10 | 16 |
| Referencia frente a Grafo final | 12 | 29 |
| Grafo final frente a Tripletas | 31 | 17 |
| corpus-v3-01 frente a Grafo final | 12 | 35 |
