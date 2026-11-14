# Roster personnel — preuves du changement

Lot du 14 novembre 2026, demandé pour partager les agents entre projets après
installation personnelle du skill. Baseline :
`f96c09e22d01950c1a995286f39fad11d66e5fa4`, checkout propre.
Portée : scripts roster/Doctor, branches qui les consomment, documentation et
tests sur fixtures. Aucun roster réel, installation, modèle, commit ou push n'est
modifié par ce lot. Les fixtures sont créées dans des répertoires
temporaires puis supprimées.

## Hypothèse et critères

Sur les usages depuis le dossier personnel et deux projets, séparer la résolution
du roster de la racine projet doit conserver un inventaire unique, sans écrire
dans les projets ni reprendre automatiquement leurs anciens inventaires. Un
échec d'isolation, une écriture sans cible vérifiée, ou la perte des contrôles de
sélection/approbation rejette cette hypothèse.

Critères : commandes roster indépendantes du répertoire courant ; Doctor personnel
sans projet ; Task avec projet obligatoire ; installation personnelle séparée de
la préparation projet ; sélection et exclusions conservées ; absence de migration
implicite ; plan lié à la cible et à la base approuvée ; deux writers coopérants
ne peuvent pas appliquer simultanément. Rétrospective conservée dans le run,
promotion globale limitée aux leçons transversales approuvées.

## Sources et décision

Sources consultées le 14 novembre 2026 :

- [Vercel Skills, Install a Skill](https://github.com/vercel-labs/skills#install-a-skill) :
  le défaut est une installation projet ; `-g` rend le skill disponible entre
  projets. Conséquence : installation globale explicite dans le README et
  séparation entre l'installation du skill et ses données personnelles. Cette
  documentation ne définit pas le stockage métier du roster.
- [Python, os.replace](https://docs.python.org/3/library/os.html#os.replace) et
  [os.open](https://docs.python.org/3/library/os.html#os.open) : remplacement atomique
  d'un chemin et flags de création exclusive. Contre-exemple à la simple
  centralisation : remplacer chaque fichier atomiquement ne verrouille pas la
  séquence lecture/vérification/écriture et ne rend pas deux fichiers transactionnels.
  Conséquence : verrou exclusif sur apply, vérification de cible et hashes sous
  verrou ; limites de crash et d'éditeurs non coopérants explicites.
- `writing-for-agents` de `mattpocock/skills`, source et chemin vérifiés dans
  `skills-lock.json`, fichiers locaux lus intégralement. Empreintes conformes
  aux prérequis de [la procédure](skill-improvement.md#writing-for-agents) :
  `SKILL.md` : `551adca942227b44192edba88acd4e8db911f0121ce58ad16944ccf6a896a74a` ;
  `SKILL-MECHANICS.md` :
  `c768e6307c7c10728c401c213f2c4ba71c542127eeb7ad2956aabd15a0fa0059`.
  Conséquence : stockage défini dans ROSTER-FORMAT, autorisations dans RULES,
  nouvelle branche INIT-PROJECT atteinte par le routeur, procédures détaillées
  retirées de l'initialisation personnelle.

## Contrôles reproductibles

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -q
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_global_roster.py -q
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/scripts/doctor.py --self-test
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/scripts/roster.py --self-test
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/scripts/check_roster.py --self-test
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/scripts/check_skill_hygiene.py skills/luucycle
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/luucycle/check_links.py
git diff --check
```

Avant modification : 279 tests, succès, 2 live ignorés. Les 8 premiers nouveaux
cas exécutés sur l'ancien code ont échoué (7 échecs, 1 erreur), notamment sélection
locale, absence de cible globale et exigence de dépôt pour Doctor personnel.
La suite étendue ajoute les chemins négatifs : ancienne version de plan,
verrou détenu, erreur d'écriture, stockage personnel via symlink, dépendance
présente seulement dans le projet, et contrats documentaires de portée.

Avant corrections de revue : 295 tests, succès, 2 live ignorés, dont 16 nouveaux tests
de portée personnelle. Les self-tests de Doctor, roster et check_roster passent.
Le contrôle d'hygiène couvre 19 fichiers et ne relève aucune violation ; tous les
liens locaux sont valides et `git diff --check` ne relève aucun défaut.

La revue indépendante de `/root/review_personal_roster`, en contexte neuf et en
lecture seule, porte sur le diff depuis la baseline ainsi que les nouveaux
fichiers. Une première tentative a été interrompue par un quota ; la reprise a
rejoué les 16 tests ciblés avec succès et signalé deux contre-exemples :

- `HOME` vide ou relatif reprenait le roster du répertoire courant. Le résolveur
  partagé refuse maintenant cette configuration avant toute lecture ou diagnostic ;
  seuls les environnements sans `HOME` utilisent le home fourni par la plateforme.
- Deux promotions de WARNINGS pouvaient comparer la même baseline puis s'écraser.
  Le contrat exige désormais comparaison, écriture et readback dans une seule
  opération sous le verrou partagé ; sinon la promotion reste non enregistrée.
  Cette correction est documentaire, pas une preuve d'exécution agent.

Les 18 tests ciblés échouaient sur les deux manques (20 échecs avec les sous-cas)
puis passent après correction. Lors du premier essai négatif, la nouvelle fixture
Doctor héritait du CLI Orca réel : ses commandes de diagnostic en lecture seule
ont été tentées. Ce défaut d'isolation a été corrigé avant le second contrôle rouge
en imposant une cible Orca temporaire inexistante et un CODEX_HOME temporaire.
Aucun modèle ou worker n'a été lancé ; ces diagnostics ne servent pas de preuve
runtime.

Résultat final : **297 tests, succès, 2 live ignorés**, en 16,344 s. Les trois
self-tests, le contrôle d'hygiène (19 fichiers, 0 violation), les liens locaux et
`git diff --check` passent. La revue indépendante a revérifié les deux corrections,
rejoué les 18 tests ciblés et rendu : **deux findings résolus, aucun nouveau finding**.
La clarification du bootstrap, la réapprobation en cas de texte modifié et
l'isolation du diagnostic sont incluses dans cette seconde lecture.

Cible finale : les 23 fichiers modifiés ou ajoutés hors ce compte rendu, depuis
la baseline indiquée. Empreinte SHA-256 du manifeste trié de lignes
`<SHA-256 des octets>  <chemin relatif>\n` :
`69de79ced36119827d5ad8faa7473fcbd3b5cff75de0c016fc0bb0bf23e07429`.
Aucun fichier de production ou test n'a changé après ce verdict.

Décision : accepté pour les comportements exécutables contrôlés sur fixtures et
les contrats documentaires revus ; comportement agent et lancement runtime non
évalués. Aucun commit, push, installation ou import de roster réel effectué.

## Limites

`agent behavior: NOT_EVALUATED`. Les tests exécutent les scripts sur des données
synthétiques ; les contrats textuels ne prouvent pas le comportement d'un agent.
Les anciens rosters locaux sont conservés et ignorés ; leur import reste une
décision explicite. Les plans version 1 et les arguments de racine projet des
anciens CLI roster sont refusés. Le verrou ne rend pas la paire de fichiers
atomique en cas de crash et ne protège pas contre les écritures manuelles ; un
verrou abandonné exige une vérification puis une suppression autorisée.
