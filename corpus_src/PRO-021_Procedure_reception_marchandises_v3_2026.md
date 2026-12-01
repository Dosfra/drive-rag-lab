---
file: PRO-021_Procedure_reception_marchandises_v3_2026
folder: Operations
format: docx
language: fr
---
# PRO-021 Procédure de réception des marchandises

Référence : PRO-021 | Version 3 | Date d'application : 1er juin 2026 | Propriétaire : Direction des opérations

Cette version 3 remplace la version 2 du 12 mars 2023. Les principaux changements portent sur la fréquence des contrôles de température et le délai de déclaration des non-conformités.

## 1. Objet

Cette procédure décrit les contrôles à effectuer lors de la réception d'un camion de marchandises sous température dirigée, sur tous les sites NordFroid.

## 2. Contrôles à l'arrivée du camion

1. Vérifier que le camion a réservé un créneau. Un camion sans créneau est déchargé seulement si un quai est libre.
2. Vérifier le bon de livraison et le numéro de commande dans FrigoWMS.
3. Relever la température affichée par le groupe froid avant l'ouverture des portes.
4. Récupérer le ticket ou le fichier de l'enregistreur de température du camion pour tout le trajet.
5. Vérifier que les palettes portent une étiquette logistique SSCC lisible.

## 3. Contrôle des températures

La fréquence de contrôle dépend de la classe de température :

| Classe | Fréquence de contrôle |
|---|---|
| Ultra-frais | toutes les palettes |
| Frais | une palette sur trois |
| Surgelés et glaces | une palette sur trois, mesure entre deux colis |
| Fruits et légumes | une palette sur cinq |
| Produits de santé | toutes les palettes, avec lecture de l'indicateur de température |

Les seuils de refus sont ceux de la procédure PRO-001 (règles de température de la chaîne du froid). Par exemple, un lot de surgelés mesuré au-dessus de -15 °C est refusé.

## 4. Contrôle visuel

Pour chaque palette : intégrité du film et des colis, absence de condensation ou de givre anormal, date limite (DLC ou DDM) compatible avec la commande.

## 5. Non-conformités

Toute non-conformité constatée à la réception (température, casse, quantité, étiquetage) doit être déclarée au fournisseur dans un délai de 24 heures après la réception. La déclaration est saisie dans FrigoWMS, qui envoie automatiquement un e-mail au fournisseur avec les photos.

Un lot non conforme pour la température est refusé ou bloqué en statut QUAR. Il n'est jamais mis en stock avec les produits conformes.

## 6. Mise en stock

Les palettes conformes de surgelés et d'ultra-frais sont mises en stock dans les 20 minutes après le déchargement. Les autres palettes sont mises en stock dans l'heure.
