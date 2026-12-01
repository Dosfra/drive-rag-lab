---
file: PRO-014_Gestion_des_alertes_entrepot
folder: Operations
format: docx
language: fr
---
# PRO-014 Gestion des alertes d'entrepôt et de transport

Référence : PRO-014 | Version 5 | Date d'application : 2 avril 2026 | Propriétaire : Direction des opérations | Diffusion : équipes d'exploitation

## 1. Objet

Cette procédure décrit la conduite à tenir pour chaque code d'alerte remonté par la supervision des entrepôts et des véhicules. Chaque alerte a un code, une priorité et un délai de prise en charge. Le chef d'équipe de quart est responsable du traitement des alertes de son périmètre.

## 2. Liste des codes d'alerte

| Code | Signification | Priorité | Prise en charge |
|---|---|---|---|
| ALR-101 | Porte de quai ouverte plus de 5 minutes | P3 | 15 minutes |
| ALR-204 | Température d'une chambre froide positive au-dessus de +4 °C pendant plus de 10 minutes | P2 | 10 minutes |
| ALR-205 | Température d'une chambre froide négative au-dessus de -18 °C pendant plus de 10 minutes | P2 | 10 minutes |
| ALR-311 | Panne du groupe froid (compresseur ou évaporateur) | P1 | immédiate |
| ALR-312 | Personne enfermée : bouton d'alarme intérieur d'une chambre froide | P0, priorité absolue | immédiate |
| ALR-330 | Coupure de l'alimentation électrique secteur | P1 | immédiate |
| ALR-405 | Écart d'inventaire supérieur à 2 % sur un emplacement | P3 | dans la journée |
| ALR-520 | Défaut de l'enregistreur de température d'un camion | P2 | 30 minutes |

## 3. ALR-204 : dépassement de température en chambre positive

1. Vérifier que la porte de la chambre et le rideau à lanières sont bien fermés.
2. Contrôler l'affichage du groupe froid et noter la température relevée.
3. Si la température reste au-dessus de +4 °C pendant 30 minutes, ou si elle atteint +6 °C, transférer les palettes vers la chambre de secours C3 (à Lesquin) ou vers la chambre tampon du site.
4. Bloquer les lots concernés avec le statut QUAR dans FrigoWMS.
5. Prévenir le chef d'équipe et le service QHSE.
6. Consigner l'incident dans le registre des incidents froid, avec les heures et les températures.

Le transfert des palettes doit être terminé en 45 minutes maximum après le déclenchement de l'alerte.

## 4. ALR-205 : dépassement de température en chambre négative

1. Ne pas ouvrir la chambre inutilement : chaque ouverture fait remonter la température.
2. Vérifier la porte et le dégivrage en cours. Un dégivrage programmé peut provoquer une remontée courte et normale.
3. Si la température dépasse -15 °C, bloquer les lots en statut QUAR et prévenir le service QHSE, qui décide du sort des produits.
4. Si le groupe froid est en panne, appliquer aussi la conduite ALR-311.

## 5. ALR-311 : panne du groupe froid

1. Appeler immédiatement l'astreinte maintenance froid au 01 99 00 41 00 (24h/24, 7j/7).
2. Prévenir le responsable de site.
3. Garder toutes les portes de la chambre fermées.
4. Relever la température toutes les 15 minutes et la noter dans le registre.
5. Ne jamais tenter de réparer soi-même le groupe froid : les fluides frigorigènes sont dangereux.

## 6. ALR-312 : personne enfermée

ALR-312 a la priorité absolue (P0) sur toutes les autres alertes.

1. Deux personnes se rendent immédiatement à la chambre concernée.
2. Ouvrir la porte avec la poignée extérieure ou le badge de secours.
3. Si la personne est blessée ou en hypothermie, appeler le 112 et le sauveteur secouriste du travail (SST).
4. Le chef d'équipe rédige un rapport d'incident le jour même.

## 7. ALR-330 : coupure secteur

Appliquer le plan de continuité en cas de coupure électrique (PRO-050).

## 8. ALR-405 : écart d'inventaire

Faire un recomptage de l'emplacement dans la journée. Si l'écart est confirmé, l'équipe stock analyse les mouvements des 7 derniers jours dans FrigoWMS.

## 9. ALR-520 : défaut de l'enregistreur camion

Le chauffeur s'arrête dans un lieu sûr, prévient le dispatch transport et relève manuellement la température toutes les 30 minutes jusqu'à la fin de la tournée. Voir aussi le manuel chauffeur (Driver Handbook).
