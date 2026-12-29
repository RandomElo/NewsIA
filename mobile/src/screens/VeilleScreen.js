import React, { useState, useEffect, useCallback } from 'react';
import {
    View,
    Text,
    FlatList,
    StyleSheet,
    TouchableOpacity,
    ActivityIndicator,
    RefreshControl,
    BackHandler,
    Linking,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ChevronLeft, ChevronRight } from 'lucide-react-native';
import { fetchVeille } from '../api/veille';

const CLE_CACHE = 'veille_cache';

// Seuls les liens http(s) sont ouverts
function ouvrir(url) {
    if (/^https?:\/\//i.test(url || '')) Linking.openURL(url);
}

// Page « Veille tech » : les catégories, puis au clic la liste des articles à aller lire
export default function VeilleScreen({ actif }) {
    const [categories, setCategories] = useState([]);
    const [choix, setChoix] = useState(null); // id de la catégorie ouverte
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState(null);

    const charger = useCallback(async () => {
        setError(null);
        try {
            const data = await fetchVeille();
            setCategories(data);
            AsyncStorage.setItem(CLE_CACHE, JSON.stringify(data)).catch(() => {});
        } catch (e) {
            console.warn(e);
            try {
                const raw = await AsyncStorage.getItem(CLE_CACHE);
                if (raw) {
                    setCategories(JSON.parse(raw));
                    setError('Hors-ligne : affichage de la version en cache');
                } else {
                    setError('Impossible de joindre le serveur.');
                }
            } catch (err) {
                setError('Impossible de joindre le serveur.');
            }
        } finally {
            setLoading(false);
            setRefreshing(false);
        }
    }, []);

    useEffect(() => {
        charger();
    }, [charger]);

    // Le retour Android referme la liste d'articles avant de quitter l'onglet
    useEffect(() => {
        if (!actif || !choix) return undefined;
        const abonnement = BackHandler.addEventListener('hardwareBackPress', () => {
            setChoix(null);
            return true;
        });
        return () => abonnement.remove();
    }, [actif, choix]);

    const categorie = categories.find((c) => c.id === choix);
    const onRefresh = () => {
        setRefreshing(true);
        charger();
    };

    const messageVide = loading || error ? null : (
        <Text style={styles.vide}>Aucun article de veille pour le moment.</Text>
    );

    if (categorie) {
        return (
            <SafeAreaView style={styles.container} edges={['top']}>
                <View style={styles.header}>
                    <TouchableOpacity onPress={() => setChoix(null)} accessibilityLabel="Retour" style={styles.retour}>
                        <ChevronLeft size={24} color="#1a73e8" />
                    </TouchableOpacity>
                    <Text style={styles.titre} numberOfLines={1}>{categorie.nom}</Text>
                </View>
                <FlatList
                    data={categorie.articles}
                    keyExtractor={(item) => item.url}
                    refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
                    contentContainerStyle={styles.liste}
                    renderItem={({ item }) => (
                        <TouchableOpacity style={styles.article} onPress={() => ouvrir(item.url)}>
                            <Text style={styles.articleTitre}>{item.titre}</Text>
                            {!!item.description && (
                                <Text style={styles.articleDescription} numberOfLines={3}>{item.description}</Text>
                            )}
                            <Text style={styles.articleSource}>{item.source}</Text>
                        </TouchableOpacity>
                    )}
                />
            </SafeAreaView>
        );
    }

    return (
        <SafeAreaView style={styles.container} edges={['top']}>
            <View style={styles.header}>
                <Text style={styles.titre}>Veille tech</Text>
            </View>
            {loading ? (
                <View style={styles.center}>
                    <ActivityIndicator size="large" color="#1a73e8" />
                </View>
            ) : (
                <FlatList
                    data={categories}
                    keyExtractor={(item) => item.id}
                    refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
                    contentContainerStyle={styles.liste}
                    ListHeaderComponent={error ? <Text style={styles.erreur}>{error}</Text> : null}
                    ListEmptyComponent={messageVide}
                    renderItem={({ item }) => (
                        <TouchableOpacity style={styles.categorie} onPress={() => setChoix(item.id)}>
                            <View style={styles.categorieTexte}>
                                <Text style={styles.categorieNom}>{item.nom}</Text>
                                <Text style={styles.categorieNb}>
                                    {item.nbArticles} article{item.nbArticles > 1 ? 's' : ''}
                                </Text>
                            </View>
                            <ChevronRight size={20} color="#888" />
                        </TouchableOpacity>
                    )}
                />
            )}
        </SafeAreaView>
    );
}

const styles = StyleSheet.create({
    container: { flex: 1, backgroundColor: '#f5f5f5' },
    header: {
        flexDirection: 'row',
        alignItems: 'center',
        padding: 16,
        backgroundColor: '#fff',
        borderBottomWidth: 1,
        borderBottomColor: '#eee',
        gap: 8,
    },
    retour: { padding: 4, marginLeft: -8 },
    titre: { flex: 1, fontSize: 18, fontWeight: '700', color: '#1a1a1a' },
    liste: { paddingVertical: 8, paddingBottom: 24 },
    categorie: {
        flexDirection: 'row',
        alignItems: 'center',
        backgroundColor: '#fff',
        borderRadius: 12,
        padding: 16,
        marginHorizontal: 16,
        marginVertical: 6,
        elevation: 2,
        shadowColor: '#000',
        shadowOffset: { width: 0, height: 1 },
        shadowOpacity: 0.08,
        shadowRadius: 4,
    },
    categorieTexte: { flex: 1 },
    categorieNom: { fontSize: 16, fontWeight: '700', color: '#1a1a1a' },
    categorieNb: { fontSize: 13, color: '#666', marginTop: 2 },
    article: {
        backgroundColor: '#fff',
        borderRadius: 12,
        padding: 16,
        marginHorizontal: 16,
        marginVertical: 6,
        elevation: 2,
        shadowColor: '#000',
        shadowOffset: { width: 0, height: 1 },
        shadowOpacity: 0.08,
        shadowRadius: 4,
    },
    articleTitre: { fontSize: 16, fontWeight: '700', color: '#1a73e8' },
    articleDescription: { fontSize: 14, lineHeight: 20, color: '#333', marginTop: 6 },
    articleSource: { fontSize: 12, color: '#888', marginTop: 8 },
    center: { padding: 24, alignItems: 'center' },
    vide: { color: '#888', fontSize: 15, textAlign: 'center', padding: 24 },
    erreur: { color: '#d32f2f', textAlign: 'center', padding: 12, fontSize: 13 },
});
