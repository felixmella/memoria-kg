# Licence of the data

The data in this folder is derived from [Memoria Chilena](https://www.memoriachilena.gob.cl/),
the site of the Biblioteca Nacional de Chile, whose texts are published under the Creative
Commons Attribution-ShareAlike 3.0 Unported licence (CC BY-SA 3.0). It is shared under the
same licence: <https://creativecommons.org/licenses/by-sa/3.0/>.

It covers:

- `corpus/` and `input/`: the texts of the minisites, as collected;
- `output/`: the extractions, which quote the texts sentence by sentence;
- `snapshots/`: the knowledge graphs, whose statements keep their source sentences;
- `audit/`, `figures/` and `samples/`: the labelling sheets, pictures and samples made from
  them.

**Attribution.** Source texts: Memoria Chilena, Biblioteca Nacional de Chile, CC BY-SA 3.0.
The extractions and the graphs are an adaptation by Félix Mella (2026), made with the code in
this repository. Every statement in the graphs keeps the URL of its minisite.

The scripts in this folder (`audit/step1-accuracy/*.py`) are code, under the MIT licence of the
repository (`../../LICENSE`).
