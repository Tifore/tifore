# Tifore

[English](README.md) | Français

> Simple by design. Powerful by nature.

Tifore est un langage de programmation généraliste, compilé nativement et conçu pour être simple, performant, sûr et multiplateforme.

Son objectif est de permettre aux développeurs de créer aussi bien des applications de bureau, des serveurs, des jeux vidéo, des simulations que des systèmes embarqués.

## Objectifs

- Une syntaxe intuitive et lisible.
- Des performances élevées.
- Une gestion sécurisée de la mémoire.
- Une compilation native basée sur LLVM.
- Une compatibilité avec Windows, Linux et macOS.
- Un contrôle avancé pour les développeurs qui en ont besoin.

## Exemple de syntaxe envisagée

```tifore
fn main() {
    println("Hello, World!");
}
```

## Le compilateur

Le compilateur officiel de Tifore, nommé `tiforec`, est développé en C++26 et utilise CMake et Ninja. LLVM constituera son futur backend.

## État du développement

Tifore est actuellement en phase de développement initial. L'environnement de compilation et de débogage est opérationnel sous Windows.

Le compilateur ne permet pas encore de compiler les fichiers source `.tfr`.

## Contribuer

Consultez le [guide de contribution](CONTRIBUTING.md) et les [commandes en français](docs/development/developer-tools.fr.md).
Pour vérifier les scripts hors ligne, utilisez `python -B tools/verify.py --tools-only` sous Windows
ou `python3 -B tools/verify.py --tools-only` sous Linux et macOS.

Après installation de l’outil facultatif, `git tifore test` compile le projet et lance CTest.

## Licence

Tifore est distribué sous la licence Apache 2.0. Consultez le fichier [LICENSE](LICENSE) pour plus d'informations.
