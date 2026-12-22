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

Consultez le [guide de vérification en français](docs/development/verification.fr.md) et le [guide de contribution](CONTRIBUTING.md). Depuis la racine du dépôt, lancez `python -B tools/verify.py` sous Windows ou `python3 -B tools/verify.py` sous Linux et macOS.

Pour une expérience de développement guidée, consultez la documentation de l’[outil de développement Tifore](docs/development/developer-tools.md) (facultatif, en anglais). Git Flow et GitHub restent utilisables directement.

## Licence

Tifore est distribué sous la licence Apache 2.0. Consultez le fichier [LICENSE](LICENSE) pour plus d'informations.
