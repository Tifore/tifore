# Tester localement

Depuis la racine du dépôt, lance `python -B tools/verify.py --tools-only`.
Sous Linux et macOS, utilise `python3`. Cette étape vérifie les scripts Python
et le programme d’installation de ta plateforme, sans contacter GitHub.

Avec CMake 4.5.2+, CTest et un compilateur C++26, lance `git tifore test`.
Les résultats de compilation restent dans `build/local`. Si le générateur
change, utilise un nouveau dossier de compilation.

Pour une vérification complète, lance `git tifore check` ou
`python -B tools/verify.py --full`. Le script vérifie les versions, compile
en Debug et Release, lance CTest puis teste les archives. Les lignes
`Correctly rejected` indiquent que les cas invalides ont bien été refusés.
Une erreur du compilateur ou de configuration interrompt la suite.

Avant une PR, relis `git diff --cached` et exécute `git diff --cached --check`.
Consulte le [guide des commandes](developer-tools.fr.md) pour publier ta branche.
