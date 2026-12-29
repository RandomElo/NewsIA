import React, { useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';
import { Newspaper, Cpu } from 'lucide-react-native';
import HomeScreen from './src/screens/HomeScreen';
import VeilleScreen from './src/screens/VeilleScreen';

const ONGLETS = [
  { id: 'actus', nom: 'Actus', Icone: Newspaper },
  { id: 'veille', nom: 'Veille tech', Icone: Cpu },
];

function Contenu() {
  const [onglet, setOnglet] = useState('actus');
  const insets = useSafeAreaInsets();

  return (
    <View style={styles.racine}>
      {/* Les deux écrans restent montés : l'état (date, liste ouverte) survit au changement d'onglet */}
      <View style={[styles.ecran, onglet !== 'actus' && styles.cache]}>
        <HomeScreen />
      </View>
      <View style={[styles.ecran, onglet !== 'veille' && styles.cache]}>
        <VeilleScreen actif={onglet === 'veille'} />
      </View>
      <View style={[styles.barre, { paddingBottom: insets.bottom }]}>
        {ONGLETS.map(({ id, nom, Icone }) => {
          const actif = onglet === id;
          return (
            <TouchableOpacity key={id} style={styles.onglet} onPress={() => setOnglet(id)}>
              <Icone size={22} color={actif ? '#1a73e8' : '#888'} />
              <Text style={[styles.ongletTexte, actif && styles.ongletActif]}>{nom}</Text>
            </TouchableOpacity>
          );
        })}
      </View>
    </View>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <StatusBar style="auto" />
      <Contenu />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  racine: { flex: 1, backgroundColor: '#f5f5f5' },
  ecran: { flex: 1 },
  cache: { display: 'none' },
  barre: {
    flexDirection: 'row',
    backgroundColor: '#fff',
    borderTopWidth: 1,
    borderTopColor: '#eee',
  },
  onglet: { flex: 1, alignItems: 'center', paddingVertical: 8, gap: 2 },
  ongletTexte: { fontSize: 12, color: '#888', fontWeight: '600' },
  ongletActif: { color: '#1a73e8' },
});
