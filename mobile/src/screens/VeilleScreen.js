import React, { useState, useEffect, useCallback } from 'react';
import {
    View,
    Text,
    FlatList,
    StyleSheet,
    TouchableOpacity,
    ActivityIndicator,
    RefreshControl,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { SafeAreaView } from 'react-native-safe-area-context';
import { fetchVeille } from '../api/veille';
import { ouvrirLien } from '../utils/liens';
import { formatDisplayDate, toIso } from '../utils/dates';

const CLE_CACHE = 'veille_articles_cache';

// Jour local de récupération (l'ancien cache n'a que la date de publication)
const jourRecuperation = (article) => toIso(new Date(article.ajout || article.date));

// Page « Veille tech » : une seule liste, séparée par jour de récupération, les plus intéressants d'abord
export default function VeilleScreen() {
    const [articles, setArticles] = useState([]);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [error, setError] = useState(null);

    const charger = useCallback(async () => {
        setError(null);
        try {
            const data = await fetchVeille();
            setArticles(data);
            AsyncStorage.setItem(CLE_CACHE, JSON.stringify(data)).catch(() => {});
        } catch (e) {
            console.warn(e);
            try {
                const raw = await AsyncStorage.getItem(CLE_CACHE);
                if (raw) {
                    setArticles(JSON.parse(raw));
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

    const onRefresh = () => {
        setRefreshing(true);
        charger();
    };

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
                    data={articles}
                    keyExtractor={(item) => item.url}
                    refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
                    contentContainerStyle={styles.liste}
                    ListHeaderComponent={error ? <Text style={styles.erreur}>{error}</Text> : null}
                    ListEmptyComponent={error ? null : (
                        <Text style={styles.vide}>Aucun article de veille pour le moment.</Text>
                    )}
                    renderItem={({ item, index }) => {
                        const jour = jourRecuperation(item);
                        const nouveauJour = index === 0 || jour !== jourRecuperation(articles[index - 1]);
                        return (
                            <>
                                {nouveauJour && (
                                    <View style={styles.separation}>
                                        <View style={styles.trait} />
                                        <Text style={styles.jour}>{formatDisplayDate(jour)}</Text>
                                        <View style={styles.trait} />
                                    </View>
                                )}
                                <TouchableOpacity style={styles.article} onPress={() => ouvrirLien(item.url)}>
                                    <Text style={styles.articleTitre}>{item.titre}</Text>
                                    <Text style={styles.articleDescription}>{item.description}</Text>
                                    <Text style={styles.articleSource}>{item.source}</Text>
                                </TouchableOpacity>
                            </>
                        );
                    }}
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
    titre: { flex: 1, fontSize: 18, fontWeight: '700', color: '#1a1a1a' },
    liste: { paddingVertical: 8, paddingBottom: 24 },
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
    separation: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 10,
        marginHorizontal: 16,
        marginVertical: 8,
    },
    trait: { flex: 1, height: 1, backgroundColor: '#ccc' },
    jour: { fontSize: 12, fontWeight: '600', color: '#666' },
    articleTitre: { fontSize: 16, fontWeight: '700', color: '#1a73e8' },
    articleDescription: { fontSize: 14, lineHeight: 20, color: '#333', marginTop: 6 },
    articleSource: { fontSize: 12, color: '#888', marginTop: 8 },
    center: { padding: 24, alignItems: 'center' },
    vide: { color: '#888', fontSize: 15, textAlign: 'center', padding: 24 },
    erreur: { color: '#d32f2f', textAlign: 'center', padding: 12, fontSize: 13 },
});
