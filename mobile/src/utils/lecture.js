import { useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

// Un résumé resté affiché ce temps-là (écran visible, appli au premier plan) est considéré comme lu
export const DELAI_LECTURE = 4000;

export function useLectureAuto(visibles, actif, marquer) {
    const [premierPlan, setPremierPlan] = useState(true);
    const minuteurs = useRef(new Map());
    const marquerRef = useRef(marquer);
    marquerRef.current = marquer;

    useEffect(() => {
        const abonnement = AppState.addEventListener('change', (etat) => setPremierPlan(etat === 'active'));
        return () => abonnement.remove();
    }, []);

    // Un minuteur par résumé visible, annulé s'il quitte l'écran avant la fin
    useEffect(() => {
        const enCours = minuteurs.current;
        const voulus = new Set(actif && premierPlan ? visibles : []);
        enCours.forEach((id, titre) => {
            if (!voulus.has(titre)) {
                clearTimeout(id);
                enCours.delete(titre);
            }
        });
        voulus.forEach((titre) => {
            if (!enCours.has(titre)) enCours.set(titre, setTimeout(() => marquerRef.current(titre), DELAI_LECTURE));
        });
    }, [visibles, actif, premierPlan]);

    useEffect(() => () => minuteurs.current.forEach(clearTimeout), []);
}
