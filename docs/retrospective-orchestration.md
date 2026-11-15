# Rétrospective luucycle — alias Orca et portée du roster

Analyse du 15 novembre 2026 sur la révision
`68f6fafd9b0ee9afe3008ff69d1f9ae2ee1f6686`, checkout initial propre.
La rétrospective fournie signale deux blocages. Sans trace de son exécution,
les contrôles ci-dessous établissent les contrats et comportements sur fixtures,
pas la cause certaine de cet incident.

## Alias Orca absent

**Observation rapportée.** Le préflight d'un agent `agy:*` échoue avec
`missing Orca Agent; never infer an alias from Agent ID, CLI, or Command`.

**Preuve locale.** Dans [doctor.py](../skills/luucycle/scripts/doctor.py),
`check_launch_entry` produit ce message quand le champ est absent.
`run_diagnostic` exige un contrôle CLI et un contrôle de lancement réussis
pour chaque Agent ID passé à `--selected-agent`, quel que soit son préfixe.
Le [contrat d'alias](../skills/luucycle/ROSTER-FORMAT.md#rostermd) distingue
l'ID stable, le produit CLI, l'exécutable et l'alias Orca.

**Portée.** Un ancien roster sans alias reste lisible et peut passer la validation
du roster. Son agent ne satisfait pas le préflight de lancement. Le défaut d'un
agent non sélectionné ne bloque pas à lui seul un autre agent valide.

**Friction documentaire.** Avant ce lot, l'étape 2 de
[ROSTER-ADD.md](../skills/luucycle/ROSTER-ADD.md#steps) demandait les flags de
modèle et de confirmation. Son critère de fin ne demandait pas de résultat pour
l'alias. L'étape 4 demandait les champs obligatoires du format, alors que
`Orca Agent` est optionnel pour préserver la lecture des anciens rosters.
Cette ambiguïté peut expliquer une omission ; son effet sur un agent reste
une hypothèse.

**Action retenue.** Le parcours d'ajout demande désormais un alias étayé par
les sources du préflight, ou un résultat `UNKNOWN` avec lancement non établi.
La proposition reprend l'alias vérifié. Le format reste propriétaire des règles
de vérification ; aucun mapping automatique `agy:*` → `antigravity` n'est ajouté.
Les entrées existantes relèvent de `roster edit`.

## Recherche d'un roster local au projet

**Observation rapportée.** Doctor et le sélecteur chercheraient le roster dans
`<repo-root>/.agents/luucycle/`, malgré un inventaire personnel déjà présent.

**Preuve historique.** À la révision `f96c09e22d01950c1a995286f39fad11d66e5fa4`,
`roster.py:roster_paths` construisait ce chemin depuis sa racine fournie et
`doctor.py:run_diagnostic` transmettait la racine projet au validateur.
Ces sources sont consultables avec :

```bash
git show f96c09e:skills/luucycle/scripts/roster.py
git show f96c09e:skills/luucycle/scripts/doctor.py
git show --stat 68f6faf
```

**État actuel.** Le commit `68f6faf` du 14 novembre 2026 a centralisé le roster
personnel. [Le contrat de stockage](../skills/luucycle/ROSTER-FORMAT.md#storage-scope)
désigne `~/.agents/luucycle/` indépendamment du projet et de l'installation du
skill. Dans `roster.py`, `main` résout `roster_home` ; Doctor utilise ce même
résolveur. Les anciens inventaires locaux restent préservés et ignorés.
Le [dossier de preuves du changement](personal-roster-evidence.md) documente
la migration du contrat et ses limites.

**Décision.** Le repli proposé ne répond pas au contrat actuel. Une ancienne copie
installée est une cause possible, à confirmer avec le chemin absolu et la version
des scripts exécutés, la commande exacte, le `HOME` effectif et le `roster_dir`
retourné. Les éventuels extraits doivent exclure les secrets. Aucun symlink,
copie locale ou import implicite n'est nécessaire au fonctionnement actuel.

## Vérification et limites

Les suites existantes exécutent les scripts sur des homes et exécutables
synthétiques temporaires. Elles couvrent les cas suivants :

| Suite | Preuves pertinentes |
| --- | --- |
| [test_orca_launch.py](../tests/test_orca_launch.py) | Alias explicite Antigravity accepté dans l'aide simulée, alias absent ou malformé refusé au préflight, ID conservé, agent sain encore utilisable |
| [test_global_roster.py](../tests/test_global_roster.py) | Inventaire identique depuis le home et deux projets, Doctor sur roster personnel, anciens inventaires ignorés, aucun repli local si le roster personnel manque |

Commandes de reproduction, depuis la racine :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_orca_launch.py -q
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_global_roster.py -q
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/scripts/check_skill_hygiene.py skills/luucycle
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/check_links.py
git diff --check
```

Baseline : 23 + 18 tests réussis, zéro skip. Hygiène : 19 fichiers, zéro
violation. Liens locaux valides et diff sans défaut d'espacement.

Pour ce lot documentaire, l'hypothèse est qu'un renvoi explicite au contrat
d'alias et un résultat obligatoire « vérifié ou inconnu » lèvent l'ambiguïté
de l'ajout. Une inférence automatique, la perte de compatibilité des anciens
rosters ou un contrat contradictoire feraient rejeter le patch. Budget : deux
passes de correction, puis décision explicite si un finding reste bloquant.

Source externe relue le 15 novembre 2026 :
[writing-for-agents, révision épinglée 3216582](https://raw.githubusercontent.com/mattpocock/skills/321658273cb1d20b76026717d027d505790106d4/skills/productivity/writing-for-agents/SKILL.md),
sections « Context pointers », « Steps and completion criteria » et « Pruning ».
Conséquence : préciser le déclencheur et le critère dans la branche, garder les
règles dans leur fichier propriétaire. Les deux fichiers locaux du skill,
résolus par `skills-lock.json`, ont les SHA-256 requis par
[la procédure](skill-improvement.md#writing-for-agents).
Cette source guide la rédaction ; elle ne mesure pas l'efficacité de ce patch.

`agent behavior: NOT_EVALUATED`. Aucun worker réel, probe modèle ou roster
personnel n'est utilisé. Le lancement effectif et la conduite du parcours
d'ajout par un agent restent non évalués.
