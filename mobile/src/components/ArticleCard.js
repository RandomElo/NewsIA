import React, { useState, useCallback } from 'react';
import {
    View, Text, TouchableOpacity,
    StyleSheet, Modal, FlatList
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import * as Clipboard from 'expo-clipboard';
import { Copy, Check, X } from 'lucide-react-native';
import { ouvrirLien } from '../utils/liens';

const SourceItem = React.memo(({ source }) => {
    if (source.lienArticle) {
        return (
            <TouchableOpacity
                style={styles.sourceItem}
                onPress={() => ouvrirLien(source.lienArticle)}
            >
                <Text style={styles.source}>
                    {source.nom || source.lienArticle}
                </Text>
                <Text style={styles.sourceUrl} numberOfLines={1}>
                    {source.lienArticle}
                </Text>
            </TouchableOpacity>
        );
    }
    return (
        <View style={styles.sourceItem}>
            <Text style={styles.sourceNoLink}>{source.nom}</Text>
        </View>
    );
});

const Separateur = () => <View style={styles.separator} />;

export default function ArticleCard({ article, lu = false, onToggleLu }) {
    const { titre, resume: contenu, sources } = article;
    const [modalVisible, setModalVisible] = useState(false);
    const [copie, setCopie] = useState(false);

    const copierTexte = () => {
        Clipboard.setStringAsync(contenu || '');
        setCopie(true);
        setTimeout(() => setCopie(false), 2000);
    };
    const renderSource = useCallback(
        ({ item: source }) => <SourceItem source={source} />,
        []
    );
    return (
        <View style={[styles.card, lu && styles.carteLue]}>
            <View style={styles.titreRow}>
                {!!titre && <Text style={styles.titre}>{titre}</Text>}
                <TouchableOpacity style={styles.copierButton} onPress={copierTexte}>
                    {copie ? (
                        <Check size={20} color="#22c55e" />
                    ) : (
                        <Copy size={20} color="#555" />
                    )}
                </TouchableOpacity>
            </View>

            {!!contenu && (
                <Text style={styles.contenu} >
                    {contenu}
                </Text>
            )}

            <View style={styles.actionsRow}>
                {Array.isArray(sources) && sources.length > 0 && (
                    <TouchableOpacity
                        style={styles.sourcesButton}
                        onPress={() => setModalVisible(true)}
                    >
                        <Text style={styles.sourcesButtonText}>
                            Voir les {sources.length} sources
                        </Text>
                    </TouchableOpacity>
                )}
                {!!onToggleLu && (
                    <TouchableOpacity
                        style={[styles.luButton, lu && styles.luButtonActif]}
                        onPress={onToggleLu}
                        accessibilityLabel={lu ? 'Marquer comme non lu' : 'Marquer comme lu'}
                    >
                        <Check size={14} color={lu ? '#fff' : '#16a34a'} />
                        <Text style={[styles.luButtonText, lu && styles.luButtonTextActif]}>
                            {lu ? 'Lu' : 'Marquer lu'}
                        </Text>
                    </TouchableOpacity>
                )}
            </View>

            {Array.isArray(sources) && sources.length > 0 && (
                <>

                    <Modal
                        visible={modalVisible}
                        animationType="slide"
                        transparent={true}
                        onRequestClose={() => setModalVisible(false)}
                    >
                        <TouchableOpacity
                            style={styles.modalOverlay}
                            activeOpacity={1}
                            onPress={() => setModalVisible(false)}
                        >
                            <SafeAreaView style={styles.modalContainer}>
                                <View style={styles.modalHeader}>
                                    <Text style={styles.modalTitre}>
                                        Sources ({sources.length})
                                    </Text>
                                    <TouchableOpacity onPress={() => setModalVisible(false)}>
                                        <X size={20} color="#888" />
                                    </TouchableOpacity>
                                </View>
                                
                                <FlatList
                                    data={sources}
                                    keyExtractor={(_, i) => String(i)}
                                    renderItem={renderSource}
                                    ItemSeparatorComponent={Separateur}
                                />
                            </SafeAreaView>
                        </TouchableOpacity>
                    </Modal>
                </>
            )}
        </View>
    );
}

const styles = StyleSheet.create({
    card: {
        backgroundColor: '#fff',
        borderRadius: 12,
        padding: 16,
        marginHorizontal: 16,
        marginVertical: 8,
        shadowColor: '#000',
        shadowOffset: { width: 0, height: 1 },
        shadowOpacity: 0.08,
        shadowRadius: 4,
        elevation: 2,
    },
    titreRow: {
        flexDirection: 'row',
        justifyContent: 'space-between',
        alignItems: 'flex-start',
        marginBottom: 8,
        gap: 8,
    },
    titre: {
        fontSize: 16,
        fontWeight: '700',
        color: '#1a1a1a',
        flex: 1,
    },
    copierButton: {
        paddingLeft:8,
        paddingVertical: 2,
        borderRadius: 6,
        borderWidth: 1,
        borderColor: "transparent",
        backgroundColor: "transparent",
    },
    contenu: {
        fontSize: 17,
        lineHeight: 25,
        color: '#333',
        textAlign: 'justify',
    },
    carteLue: { opacity: 0.55 },
    actionsRow: {
        flexDirection: 'row',
        flexWrap: 'wrap',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 8,
        marginTop: 12,
    },
    luButton: {
        flexDirection: 'row',
        alignItems: 'center',
        gap: 6,
        paddingVertical: 6,
        paddingHorizontal: 12,
        borderRadius: 6,
        borderWidth: 1,
        borderColor: '#16a34a',
    },
    luButtonActif: { backgroundColor: '#16a34a' },
    luButtonText: { fontSize: 13, color: '#16a34a', fontWeight: '600' },
    luButtonTextActif: { color: '#fff' },
    sourcesButton: {
        paddingVertical: 6,
        paddingHorizontal: 12,
        borderRadius: 6,
        borderWidth: 1,
        borderColor: '#1a73e8',
        alignSelf: 'flex-start',
    },
    sourcesButtonText: {
        fontSize: 13,
        color: '#1a73e8',
        fontWeight: '600',
    },
    modalOverlay: {
        flex: 1,
        backgroundColor: 'rgba(0,0,0,0.5)',
        justifyContent: 'flex-end',
    },
    modalContainer: {
        backgroundColor: '#fff',
        borderTopLeftRadius: 20,
        borderTopRightRadius: 20,
        maxHeight: '70%',
        paddingBottom: 24,
    },
    modalHeader: {
        flexDirection: 'row',
        justifyContent: 'space-between',
        alignItems: 'center',
        padding: 16,
        borderBottomWidth: 1,
        borderBottomColor: '#eee',
    },
    modalTitre: {
        fontSize: 16,
        fontWeight: '700',
        color: '#1a1a1a',
    },
    modalFermer: {
        fontSize: 18,
        color: '#888',
        paddingHorizontal: 4,
    },
    sourceItem: {
        paddingHorizontal: 16,
        paddingVertical: 10,
    },
    source: {
        fontSize: 14,
        color: '#1a73e8',
        fontWeight: '500',
    },
    sourceUrl: {
        fontSize: 11,
        color: '#aaa',
        marginTop: 2,
    },
    sourceNoLink: {
        fontSize: 14,
        color: '#333',
    },
    separator: {
        height: 1,
        backgroundColor: '#f0f0f0',
        marginHorizontal: 16,
    },
});