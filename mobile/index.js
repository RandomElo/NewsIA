import { registerRootComponent } from 'expo';

// Importé ici pour que la tâche de fond soit définie même quand l'appli n'est pas ouverte
import './src/utils/rappel';
import App from './App';

// registerRootComponent calls AppRegistry.registerComponent('main', () => App);
// It also ensures that whether you load the app in Expo Go or in a native build,
// the environment is set up appropriately
registerRootComponent(App);
