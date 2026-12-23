# Git Tifore en pratique

Sur une branche de travail, lance `git tifore`. La commande lit la branche et
la PR courante, vérifie les liens de fermeture et suggère la suite. Elle ne
modifie rien. Pour afficher les commandes sans contacter GitHub, utilise
`git tifore help`. Pour le détail d'une commande, essaie `git tifore help pr`.

## Un exemple avec l'issue 12

```powershell
git tifore start 12
```

Le type de branche vient des labels et de `.gitflow`. Si tu ne connais pas le
numéro, `git tifore start` affiche une liste et te laisse choisir. Si tu es
déjà sur ta branche, passe directement à la préparation de la PR.

Après tes modifications, sélectionne les fichiers voulus dans ton IDE ou avec
`git add`. Vérifie la sélection dans `git diff --cached`. Pour l'exemple,
supposons que tu as sélectionné uniquement le code et les tests de l'outil.

```powershell
git tifore pr -m "ci: simplify the developer workflow" --check
```

Cette commande vérifie la sélection, propose le commit local, lance les tests
complets, puis propose la publication. Elle n'ajoute aucun fichier à l'index.
S'il reste des fichiers non sélectionnés, elle s'arrête. Un refus de publier
ou un test en échec conserve le commit local. Pour reprendre après le commit,
utilise `git tifore pr --check` sans `-m`.

Sur une nouvelle PR, les sujets des commits proposent le titre et le résumé.
Le numéro de la branche désigne l'issue. La commande reprend son jalon,
vérifie la relation dans GitHub et synchronise les deux cartes du Project.
Une PR existante reçoit uniquement les nouveaux commits compatibles avec
une avance rapide. Elle garde sa description, son jalon et son état de brouillon.
Un refus d'accès au Project peut être traité avec `--no-track` ou avec un
mainteneur. Le compte doit toujours pouvoir lire la PR et ses liens.

## Quand fermer l'issue

| But | Commande | Effet attendu |
| --- | --- | --- |
| Publier du travail partiel | `git tifore pr` | `Refs #12`, fermeture automatique non demandée |
| Créer une PR en brouillon | `git tifore pr --draft` | Cartes en `In Progress` |
| Sortir du brouillon | `git tifore ready` | Cartes en `In Review` sauf si des corrections sont demandées |
| Demander la clôture dès la création | `git tifore pr --closes` | `Closes #12` vérifié sur la branche par défaut |
| Finaliser la référence d'une PR existante | `git tifore ready --closes` | Sort du brouillon si nécessaire, remplace la ligne `Refs` et vérifie le lien |
| Recalculer les cartes | `git tifore sync` | Vérifie la référence et les liens, puis affiche les changements avant confirmation |
| Fusionner après revue | `git tifore finish` | Attend les contrôles, fusionne et vérifie le commit de fusion avant le nettoyage |

Pour la PR #27, l'issue #12 attend encore des essais après intégration.
Garde `Refs #12`. Un champ *Development* vide est alors normal. Le jalon,
le statut du Project et les liens de fermeture sont indépendants.
La branche `ci/12-automate-pull-request-and-issue-lifecycle` et la ligne `Refs #12` doivent concorder.
Pour une ancienne branche sans numéro, précise `--issue 12` à `sync`,
`ready` ou `finish`. En cas de conflit, la commande s'arrête.
Un texte de PR ne peut pas sélectionner seul une issue.

`ready --closes` ne s'utilise que lorsque le travail est terminé.
Vérifie la description et évite de l'éditer simultanément. Si l'édition
échoue après la sortie du brouillon, relis la PR avant de reprendre.
Les changements GitHub peuvent réussir partiellement.

## Après la revue

`git tifore finish --preview` affiche le plan. `git tifore finish` exige
une PR prête et une confirmation du type `MERGE 27`. La commande vérifie
les cinq jobs attendus, lie la fusion au commit examiné et attend les
contrôles du push sur le commit de fusion. Elle ne force aucune suppression.
Une fois le sujet distant supprimé par GitHub et les contrôles réussis, elle
revient sur `develop` et nettoie la branche locale fusionnée. Si la CI tarde
ou échoue après fusion, conserve la branche et relance `git tifore finish`
une fois la CI verte. Si tu as déjà changé de branche, `git tifore cleanup 27`
reste disponible après vérification sur GitHub.

## Retrouver les commandes

| Besoin | Raccourci | Détail ou ancienne commande |
| --- | --- | --- |
| Installer | `.\setup.ps1` ou `bash setup.sh` | `setup` configure l'alias local |
| Comprendre où tu en es | `git tifore` | `status` et `help` |
| Parcourir les tâches | `git tifore issue` | `issues` reste accepté, `issue 12` affiche une tâche |
| Vérifier l'ensemble | `git tifore check` | `doctor` puis `verify --full --github` |
| Tester sans réseau | `git tifore check --offline` | `verify --tools-only` pour les scripts seuls |
| Lire les réglages GitHub | `git tifore audit` | Lecture seule, vérifier les points en attente |
| Synchroniser le tableau | `git tifore sync` | `track-pr 27 --issue 12` pour un choix explicite |
| Préparer une version | `git tifore release 0.1.0 --preview` | `hotfix` garde sa base distincte sur `main` |

Les options avancées `--title`, `--summary` et `--test` restent disponibles.
Avec un titre ou un résumé explicite, ajoute `--track` pour synchroniser
le tableau à la création. Le comportement historique des scripts est conservé.
Les téléchargements et le changement des protections restent des opérations
d'administration séparées. Voir le [guide de vérification](verification.fr.md).
