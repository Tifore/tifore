# Contribuer avec Git Tifore

[English](developer-tools.md) · [Vérifications](verification.fr.md)

## Première installation

Crée ton fork personnel de Tifore sur GitHub puis clone-le.
Depuis une copie de confiance, choisis une seule commande sous Windows.

| Commande | Effet |
| --- | --- |
| `.\setup.ps1` | Python 3.11+, Git et alias local `git tifore` |
| `.\setup.ps1 -Full` | Ajoute GitHub CLI, Git Flow Next, CMake et CTest 4.5.2+, Ninja, LLVM pour clang-format et les outils C++ de Visual Studio 18 ou plus récent |
| `.\setup.ps1 -Full -SkipNative` | Omet la chaîne C++, CMake, Ninja et LLVM |
| `.\setup.ps1 -Full -Check` | Affiche les dépendances manquantes sans rien installer |

Après confirmation, le script utilise WinGet pour les outils courants,
vérifie l’archive de Git Flow Next par SHA-256 et actualise le PATH du terminal.
Il peut ajouter les dossiers nécessaires au PATH utilisateur.

### Outils C++ sous Windows

Avec `.\setup.ps1 -Full`, vérifie le chemin proposé avant de répondre `y`.
Le script utilise les commandes Microsoft en mode silencieux. Le téléchargement
peut être volumineux et Windows peut demander une élévation de privilèges.

- `[INSTALL]` télécharge le programme d’installation stable de Build Tools.
- `[MODIFY]` ajoute les composants C++ x64 et le SDK Windows manquants.
- `[RECOVER]` cible une installation stable de Build Tools 18 incomplète
  et identifiée sans ambiguïté. Le script réessaie l’installation au même
  emplacement, puis une modification si nécessaire. Il vérifie la signature
  Microsoft des exécutables avant de les lancer.
- Si l’installation reste incomplète, `REPAIR` autorise une tentative de
  réparation qui peut réinitialiser des réglages. Entrée arrête la procédure.
  Aucune désinstallation automatique.
- `[RESTART]` demande de redémarrer Windows avant de relancer la même commande.
  `[REVIEW]` et `[BLOCKED]` signalent un problème. La ligne `[LOG]` donne le
  chemin du journal local quand il est disponible.

`.\setup.ps1 -Full -Check` vérifie les composants et les fichiers du SDK
sans installation. `git tifore test` vérifie ensuite la compilation et les tests.

Si Git lance une ancienne version de Git Flow, la ligne `[FLOW]` indique la
commande directe de la copie vérifiée. Le script préserve Git et ses alias.
Git Flow Next reste facultatif pour les commandes publiques.

Après un changement de PC, `.\setup.ps1 -Repair` ou `-Full` peut réparer
l’alias local généré si son interpréteur a disparu. Le mode de vérification
porte sur les outils. Pour examiner l’alias seul avant toute écriture, utilise
`python -B tools/tifore.py setup --repair --preview`. Les alias personnalisés
ou multiples sont conservés. Aucune connexion GitHub automatique.

Sur Linux et macOS, `bash setup.sh` prépare Git et Python. Les options
`--check` et `--full` vérifient les outils ou ajoutent GitHub CLI et Git Flow Next.

L’alias exécute les fichiers de la branche courante. Relis les scripts avant
de les lancer. Tu peux aussi utiliser [Git directement](pull-requests.md).

## Travailler hors ligne

| Commande | Résultat |
| --- | --- |
| `git tifore` | Affiche la branche et suggère la suite |
| `git tifore doctor` | Vérifie les outils locaux |
| `git tifore build` | Compile en Debug |
| `git tifore test --release` | Compile en Release et lance CTest |
| `git tifore verify --tools-only` | Teste uniquement les scripts |
| `git tifore check` | Vérifie les scripts, les deux configurations et les archives |
| `git tifore format` | Vérifie les sources du compilateur avec clang-format |
| `git tifore format --apply` | Reformate les sources suivies par Git |
| `git tifore help pr` | Détaille les options de publication |

## Proposer une correction

Les commandes en ligne nécessitent GitHub CLI connecté avec `gh auth login`.
`origin` doit désigner ton fork personnel direct ou le dépôt d’origine si tu as
les droits d’écriture. La lecture et la publication doivent viser le même dépôt.

1. Lance `git tifore start` et choisis une issue. La nouvelle branche part du
   dernier `develop` de Tifore. Pour un correctif sans issue, crée toi-même
   une branche comme `docs/clarify-setup` depuis le dernier `develop`.
2. Modifie les fichiers. Sélectionne-les dans ton IDE ou avec `git add` et
   relis `git diff --cached`.
3. Lance `git tifore pr -m "docs: clarify setup" --check`. Seuls les fichiers
   sélectionnés seront inclus. Confirme le commit local, puis la publication
   après les tests. Si tu as déjà fait le commit, omets `-m`.
4. La branche est publiée sur ton dépôt. La PR vise `Tifore/tifore:develop`.
   L’option `--draft` crée un brouillon. `git tifore ready` le soumet à la revue.
   Une branche numérotée ajoute une référence à l’issue.
5. Après des corrections, `git tifore pr --check` publie les nouveaux commits
   en conservant la description. Si un test échoue, ton commit reste local.

Pour inspecter le plan avant de publier, utilise `git tifore pr --preview` après
le commit. Sur la branche fusionnée, `git tifore cleanup --preview` affiche le
nettoyage proposé. La commande sans `--preview` vérifie que le commit est intégré
avant de supprimer la branche locale. Elle conserve ta branche distante.
