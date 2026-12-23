# Contribuer avec Git Tifore

[English](developer-tools.md) · [Vérifications](verification.fr.md)

## Première installation

Crée ton fork personnel de Tifore sur GitHub puis clone-le. Depuis la racine
d’une copie de confiance, lance `.\setup.ps1` sous Windows ou `bash setup.sh`
sous Linux et macOS. L’option `-Check` ou `--check` vérifie les outils sans
rien installer. Git et Python 3.11 ou plus récent suffisent pour créer l’alias
dans ce clone. L’option `-Full` ou `--full` inclut aussi GitHub CLI et Git Flow Next.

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
