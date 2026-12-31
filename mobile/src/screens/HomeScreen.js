import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
    View,
    Text,
    FlatList,
    StyleSheet,
    TouchableOpacity,
    ActivityIndicator,
    RefreshControl,
    AppState,
} from 'react-native';
import { Calendar, LocaleConfig } from 'react-native-calendars';
import ArticleCard from '../components/ArticleCard';
import { fetchArticlesForDate, fetchCollectesForDate, coutTotal } from '../api/articles';
import { getCachedArticles, setCachedArticles, cleanOldCache } from '../utils/cache';
import { getLus, setLu, cleanOldLus } from '../utils/lus';
import { useLectureAuto } from '../utils/lecture';
import { majRappel, recalculerRappel, initialiserRappel } from '../utils/rappel';
import { todayIso, yesterdayIso, decalerIso, formatDisplayDate, formatPrix } from '../utils/dates';
import { CalendarDays, ChevronLeft, ChevronRight, List } from 'lucide-react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

LocaleConfig.locales['fr'] = {
    monthNames: [
        'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'
    ],
    monthNamesShort: [
        'Janv.', 'Févr.', 'Mars', 'Avr.', 'Mai', 'Juin',
        'Juil.', 'Août', 'Sept.', 'Oct.', 'Nov.', 'Déc.'
    ],
    dayNames: [
        'Dimanche', 'Lundi', 'Mardi', 'Mercredi',
        'Jeudi', 'Vendredi', 'Samedi'
    ],
    dayNamesShort: [
        'Dim.', 'Lun.', 'Mar.', 'Mer.',
        'Jeu.', 'Ven.', 'Sam.'
    ],
    today: "Aujourd'hui",
};
LocaleConfig.defaultLocale = 'fr';

const VIDE = { nbArticlesRecuperes: null, resumes: [] };
// Une carte compte comme affichée quand 60 % de sa hauteur est à l'écran, ou quand elle
// occupe 60 % de l'écran (bilan du dimanche, plus haut que la zone visible)
const VISIBILITES = [
    { itemVisiblePercentThreshold: 60 },
    { viewAreaCoveragePercentThreshold: 60 },
];

// actif : faux quand l'onglet est masqué (rien ne doit alors être marqué comme lu)
export default function HomeScreen({ actif = true }) {
    const today = todayIso();
    const [derniereEdition, setDerniereEdition] = useState(yesterdayIso);
    const [selectedDate, setSelectedDate] = useState(derniereEdition);
    const [showCalendar, setShowCalendar] = useState(false);
    const [articles, setArticles] = useState(VIDE);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [refreshing, setRefreshing] = useState(false);
    const [collectes, setCollectes] = useState(null);
    const [dateAffichee, setDateAffichee] = useState(null);
    const [lus, setLus] = useState([]);
    const [visibles, setVisibles] = useState([]);
    // La FlatList exige des règles et des fonctions stables
    const parRegle = useRef(VISIBILITES.map(() => []));
    const reglesVisibilite = useRef(VISIBILITES.map((viewabilityConfig, regle) => ({
        viewabilityConfig,
        onViewableItemsChanged: ({ viewableItems }) => {
            parRegle.current[regle] = viewableItems.map((v) => v.item.titre);
            setVisibles([...new Set(parRegle.current.flat())]);
        },
    }))).current;
    const listeRef = useRef(null);
    const selectedDateRef = useRef(selectedDate);
    const derniereEditionRef = useRef(derniereEdition);
    selectedDateRef.current = selectedDate;
    derniereEditionRef.current = derniereEdition;

    useEffect(() => {
        cleanOldCache();
        cleanOldLus();
        initialiserRappel().then(recalculerRappel);
    }, []);

    // État « lu » du jour affiché
    useEffect(() => {
        let courant = true;
        setVisibles([]);
        parRegle.current = VISIBILITES.map(() => []);
        getLus(selectedDate).then((l) => courant && setLus(l));
        return () => { courant = false; };
    }, [selectedDate]);

    // La notification persistante suit la dernière édition : mise à jour à chaque chargement ou lecture
    useEffect(() => {
        if (dateAffichee && dateAffichee === selectedDate && dateAffichee >= derniereEdition && articles.resumes.length) {
            majRappel(dateAffichee, articles.resumes);
        }
    }, [articles, dateAffichee, selectedDate, derniereEdition, lus]);

    const marquerLu = async (titre) => {
        const jour = selectedDate;
        if (lus.includes(titre)) return;
        const suivant = await setLu(jour, titre, true);
        if (jour === selectedDateRef.current) setLus(suivant);
    };

    useLectureAuto(visibles, actif && !showCalendar && !loading && dateAffichee === selectedDate, marquerLu);

    // Les résumés du jour n'existent qu'après 23 h 50 : en attendant, on suit les collectes RSS
    const loadCollectes = useCallback(async (isoDate) => {
        if (isoDate !== todayIso()) {
            setCollectes(null);
            return;
        }
        try {
            const data = await fetchCollectesForDate(isoDate);
            if (isoDate === selectedDateRef.current) setCollectes(data);
        } catch (e) {
            if (isoDate === selectedDateRef.current) setCollectes(null);
        }
    }, []);

    const loadArticles = useCallback(
        async (isoDate, { forceRefresh = false } = {}) => {
            setError(null);
            loadCollectes(isoDate);
            // La dernière édition et le jour courant peuvent encore changer : jamais de cache d'abord
            const peutChanger = isoDate >= derniereEditionRef.current;

            if (!forceRefresh && !peutChanger) {
                const cached = await getCachedArticles(isoDate);
                if (cached) {
                    setArticles(cached);
                    setDateAffichee(isoDate);
                    setLoading(false);
                    setRefreshing(false);
                    return;
                }
            }

            try {
                const data = await fetchArticlesForDate(isoDate);
                if (isoDate !== selectedDateRef.current) return;
                setArticles(data);
                setDateAffichee(isoDate);
                setCachedArticles(isoDate, data);
            } catch (e) {
                console.warn(e);
                if (isoDate !== selectedDateRef.current) return;
                const cached = await getCachedArticles(isoDate);
                if (cached) {
                    setArticles(cached);
                    setDateAffichee(isoDate);
                    setError('Hors-ligne : affichage de la version en cache');
                } else {
                    setArticles(VIDE);
                    setError('Impossible de joindre le serveur.');
                }
            } finally {
                setLoading(false);
                setRefreshing(false);
            }
        },
        [loadCollectes]
    );

    useEffect(() => {
        setLoading(true);
        loadArticles(selectedDate);
    }, [selectedDate, loadArticles]);

    // Quand l'appli revient au premier plan (restée ouverte en arrière-plan), on recharge :
    // si on était sur la dernière édition et que le jour a changé, on passe à la nouvelle
    useEffect(() => {
        const abonnement = AppState.addEventListener('change', (etat) => {
            if (etat !== 'active') return;
            const nouvelleEdition = yesterdayIso();
            const etaitSurDerniere = selectedDateRef.current === derniereEditionRef.current;
            setDerniereEdition(nouvelleEdition);
            derniereEditionRef.current = nouvelleEdition;

            if (etaitSurDerniere && selectedDateRef.current !== nouvelleEdition) {
                setSelectedDate(nouvelleEdition);
            } else {
                loadArticles(selectedDateRef.current, { forceRefresh: true });
            }
        });
        return () => abonnement.remove();
    }, [loadArticles]);

    const onRefresh = () => {
        setRefreshing(true);
        loadArticles(selectedDate, { forceRefresh: true });
    };

    const onDayPress = (day) => {
        setSelectedDate(day.dateString);
        setShowCalendar(false);
    };

    const allerAuResume = (index) => {
        listeRef.current?.scrollToIndex({ index, viewOffset: 8 });
    };

    // Les cartes ont des hauteurs variables : si l'index n'est pas encore mesuré,
    // on s'en approche puis on réessaie
    const onScrollToIndexFailed = ({ index, averageItemLength }) => {
        listeRef.current?.scrollToOffset({ offset: averageItemLength * index });
        setTimeout(() => listeRef.current?.scrollToIndex({ index, viewOffset: 8 }), 100);
    };

    const { resumes, nbArticlesRecuperes } = articles;
    const cout = coutTotal(resumes);
    const nbLus = resumes.filter((r) => lus.includes(r.titre)).length;
    const derniere = collectes?.derniereCollecte;
    const suiviDuJour = collectes && [
        `${collectes.nbCollectes} passe${collectes.nbCollectes > 1 ? 's' : ''}`
            + ` · ${collectes.nbArticlesRecuperes} articles récupérés au total`,
        derniere ? `Dernière à ${derniere.heure} : ${derniere.nbArticlesFlux} articles lus dans les flux` : null,
    ].filter(Boolean).join('\n');
    const infos = [
        resumes.length ? `${resumes.length} résumé${resumes.length > 1 ? 's' : ''}` : null,
        resumes.length ? `${nbLus} lu${nbLus > 1 ? 's' : ''}` : null,
        nbArticlesRecuperes !== null ? `${nbArticlesRecuperes} articles collectés` : null,
        cout !== null ? `Coût : ${formatPrix(cout)}` : null,
    ].filter(Boolean).join(' · ');

    const sommaire = resumes.length > 0 && (
        <View style={styles.sommaire}>
            <Text style={styles.sommaireTitre}>Sommaire</Text>
            {resumes.map((resume, index) => (
                <TouchableOpacity
                    key={index}
                    style={styles.sommaireItem}
                    onPress={() => allerAuResume(index)}
                >
                    <Text style={styles.sommaireNumero}>{index + 1}.</Text>
                    <Text style={styles.sommaireTexte}>{resume.titre}</Text>
                </TouchableOpacity>
            ))}
        </View>
    );

    return (
        <SafeAreaView style={styles.container} edges={['top']}>
            <View style={styles.header}>
                <View style={styles.navJour}>
                    <TouchableOpacity
                        style={styles.fleche}
                        onPress={() => setSelectedDate(decalerIso(selectedDate, -1))}
                        accessibilityLabel="Jour précédent"
                    >
                        <ChevronLeft size={24} color="#1a73e8" />
                    </TouchableOpacity>
                    <Text style={styles.dateTitre}>{formatDisplayDate(selectedDate)}</Text>
                    <TouchableOpacity
                        style={styles.fleche}
                        onPress={() => setSelectedDate(decalerIso(selectedDate, 1))}
                        disabled={selectedDate >= today}
                        accessibilityLabel="Jour suivant"
                    >
                        <ChevronRight size={24} color={selectedDate >= today ? '#ccc' : '#1a73e8'} />
                    </TouchableOpacity>
                </View>
                {!!infos && <Text style={styles.infos}>{infos}</Text>}

                <View style={styles.buttonsRow}>
                    <TouchableOpacity
                        style={[styles.bouton, showCalendar && styles.boutonActif]}
                        onPress={() => setShowCalendar((s) => !s)}
                    >
                        <CalendarDays size={16} color={showCalendar ? '#fff' : '#1a73e8'} />
                        <Text style={[styles.boutonTexte, showCalendar && styles.boutonTexteActif]}>
                            Calendrier
                        </Text>
                    </TouchableOpacity>

                    {resumes.length > 0 && (
                        <TouchableOpacity
                            style={styles.bouton}
                            onPress={() => listeRef.current?.scrollToEnd()}
                        >
                            <List size={16} color="#1a73e8" />
                            <Text style={styles.boutonTexte}>Sommaire</Text>
                        </TouchableOpacity>
                    )}

                    {selectedDate !== derniereEdition && (
                        <TouchableOpacity
                            style={styles.bouton}
                            onPress={() => setSelectedDate(derniereEdition)}
                        >
                            <Text style={styles.boutonTexte}>Dernière édition</Text>
                        </TouchableOpacity>
                    )}
                </View>
            </View>
            {showCalendar && (
                <Calendar
                    current={selectedDate}
                    maxDate={today}
                    firstDay={1}
                    onDayPress={onDayPress}
                    markedDates={{
                        [selectedDate]: { selected: true, selectedColor: '#1a73e8' },
                    }}
                    style={styles.calendar}
                />
            )}

            {loading ? (
                <View style={styles.center}>
                    <ActivityIndicator size="large" color="#1a73e8" />
                </View>
            ) : (
                <FlatList
                    ref={listeRef}
                    data={resumes}
                    keyExtractor={(item, index) => `${dateAffichee}-${index}-${item.titre}`}
                    renderItem={({ item }) => (
                        <ArticleCard
                            article={item}
                            lu={lus.includes(item.titre)}
                            onLu={() => marquerLu(item.titre)}
                        />
                    )}
                    extraData={lus}
                    viewabilityConfigCallbackPairs={reglesVisibilite}
                    contentContainerStyle={styles.list}
                    onScrollToIndexFailed={onScrollToIndexFailed}
                    refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
                    ListHeaderComponent={error ? <Text style={styles.errorText}>{error}</Text> : null}
                    ListFooterComponent={sommaire || null}
                    ListEmptyComponent={
                        <View style={styles.center}>
                            {selectedDate === today && !!suiviDuJour && (
                                <Text style={styles.suiviDuJour}>{suiviDuJour}</Text>
                            )}
                            <Text style={styles.emptyText}>
                                {selectedDate === today
                                    ? 'Les résumés du jour sont générés à 23 h 50.'
                                    : 'Aucun résumé pour cette date.'}
                            </Text>
                        </View>
                    }
                />
            )}
        </SafeAreaView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: '#f5f5f5' },
    header: {
        padding: 16,
        backgroundColor: '#fff',
        borderBottomWidth: 1,
        borderBottomColor: '#eee',
    },
    navJour: {
        flexDirection: 'row',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: 4,
    },
    fleche: { padding: 4 },
    dateTitre: {
        flex: 1,
        textAlign: 'center',
        fontSize: 18,
        fontWeight: '700',
        color: '#1a1a1a',
    },
    infos: {
        fontSize: 13,
        color: '#666',
        textAlign: 'center',
        marginBottom: 12,
    },
    sommaire: {
        backgroundColor: '#fff',
        borderRadius: 12,
        padding: 16,
        marginHorizontal: 16,
        marginTop: 8,
    },
    sommaireTitre: {
        fontSize: 15,
        fontWeight: '700',
        color: '#1a1a1a',
        marginBottom: 6,
    },
    sommaireItem: {
        flexDirection: 'row',
        paddingVertical: 6,
        gap: 6,
    },
    sommaireNumero: { fontSize: 14, color: '#888', minWidth: 20 },
    sommaireTexte: { fontSize: 14, color: '#1a73e8', flex: 1 },
    buttonsRow: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 10,
    },
    bouton: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 6,
        paddingVertical: 7,
        paddingHorizontal: 12,
        borderRadius: 8,
        borderWidth: 1,
        borderColor: '#1a73e8',
    },
    boutonActif: { backgroundColor: '#1a73e8' },
    boutonTexte: { color: '#1a73e8', fontWeight: '600' },
    boutonTexteActif: { color: '#fff' },
    calendar: { borderBottomWidth: 1, borderBottomColor: '#eee' },
    list: { paddingBottom: 24 },
    center: { padding: 24, alignItems: 'center' },
    emptyText: { color: '#888', fontSize: 15 },
    suiviDuJour: { color: '#333', fontSize: 15, marginBottom: 8, textAlign: 'center' },
    errorText: {
        color: '#d32f2f',
        textAlign: 'center',
        padding: 12,
        fontSize: 13,
    },
});
