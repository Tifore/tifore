# Vérifier Tifore avant la fusion

## 1. Tester en une commande

Depuis la racine du dépôt sous Windows, lance `git tifore verify --full --github`.
Le script exécute les tests locaux puis, s'ils réussissent, lit la configuration
GitHub avec `gh`. Il ne modifie ni les branches ni les paramètres du dépôt.

Pour travailler hors ligne, lance `git tifore verify --full`. Sans l'alias,
utilise `python -B tools/verify.py --full`. Sous Linux ou macOS, remplace
`python` par `python3`. Il faut Python 3.11 ou plus récent, CMake 4.5.2 ou
plus récent et un compilateur compatible C++26. Les essais locaux ne demandent
ni compte GitHub ni clé privée. Les dossiers temporaires sont isolés de CLion.

| Étape | Résultat attendu avec `--full` |
| --- | --- |
| Tests Python | Deux séries terminées par `OK`, avec des réponses GitHub simulées |
| Installation | Le test du script du système réussit, y compris si des outils sont simulés absents |
| Versions | Les compteurs `rc.0` et `alpha.01` et la date `20260229` sont refusés |
| Debug puis Release | Quatre tests CTest par configuration, pour la base puis `rc.1` |
| Contrôles négatifs | `Unexpected output` et `TIFORE_UNUSED_PROBE` sont rejetés comme prévu |
| Archives | Plateforme, version, licence, SHA-256 et comportement de chaque exécutable extrait sont contrôlés |
| Fin locale | `Selected local checks passed. No GitHub writes.` |

Les lignes `Correctly rejected` indiquent les refus attendus. Visual Studio
choisit Debug ou Release à la compilation. Avec Ninja, chaque dossier reçoit
son mode à la configuration. Les archives de test sont temporaires. Aucun tag
ni aucune publication ne sont créés.

Pour un seul cycle, utilise `git tifore verify`. Pour les scripts seuls, utilise
`git tifore verify --tools-only`. Ajoute `--format` si `clang-format` est dans ton PATH.
Pour tester une préversion locale, utilise `python -B tools/verify.py --prerelease rc.1`.

## 2. Vérifier le diff et la PR

```powershell
git status --short
git diff --check
git diff --stat
```

Git omet les fichiers nouveaux du diff tant qu’ils ne sont pas indexés.
Après avoir contrôlé la liste des fichiers, indexe les changements voulus.
Relis `git diff --cached --stat` et `git diff --cached --check` avant le commit.

Pour un essai d’ensemble, crée une PR en brouillon vers `develop`. Utilise
`Refs #12`, sans demander la clôture. Indique les autres issues concernées
et distingue les essais locaux des résultats attendus sur les autres systèmes.
Contrôle la destination, les labels, le jalon et les résultats avec `gh pr checks --watch`.
Si un job échoue, consulte ses logs avant toute relance.

## 3. Vérifier les réglages distants

Ces commandes interrogent GitHub avec les droits du compte connecté.

```powershell
git tifore audit
python -B tools/github_admin.py protect develop
python -B tools/github_admin.py protect main --bootstrap
gh run list --workflow nightly-arm64.yml --event schedule --limit 3
gh run list --workflow retry-infrastructure.yml --event schedule --limit 3
```

La fin de l'audit indique que la lecture est terminée. Relis les lignes suivantes
avant de décider si l'automatisation est prête.

| Indication | Comment réagir |
| --- | --- |
| `[PENDING] … absent from develop` | Pour un nouveau workflow, refaire l'audit après la fusion dans la branche par défaut. |
| `[PENDING] No scheduled runs visible` | Vérifier les exécutions `schedule` séparément des lancements manuels. |
| `[UNKNOWN]` | La réponse manque ou les droits sont insuffisants. Vérifier l'accès avec `gh auth status`. |
| `unverified identity` ou `no confirmed match` | Vérifier l'App existante dans l'organisation, le Client ID et son installation. Ne pas recréer l'App. |
| `[CHECK]` ou `[MANUAL]` | Vérifier les permissions, le dépôt sélectionné et la politique OIDC avant activation. |

Les deux commandes `protect` ci-dessus préparent un plan et un inventaire local
privé. Elles ne changent rien sur GitHub sans `--apply` et confirmation. Sur
`main`, `--bootstrap` ne sert qu'avant l'arrivée de `ci.yml`. Après le premier
push vert sur `main`, utiliser `protect main` pour proposer les cinq contrôles.
Conserver les protections existantes si le script exige une vérification manuelle.

- [Protéger les branches](branch-protection.md) avant de configurer la confiance OIDC.
- [Tester le Project](project-automation.md) en mode `preview`, puis comparer une vraie PR et son issue.
- [Tester les archives](releases.md) par un lancement manuel après intégration du workflow.
- Vérifier séparément la Nightly ARM64 et la surveillance des relances.
- Sur chaque OS disponible, repartir d’un clone propre et vérifier l’installation
  et le lancement. Un test simulé ne valide pas une installation sur machine vierge.

Garde ouvertes les tâches qui nécessitent encore un essai réel ou une décision.
Le changement de branche par défaut, le premier tag et la publication restent
trois opérations distinctes.
