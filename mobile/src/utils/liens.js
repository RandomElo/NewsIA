import { Linking } from 'react-native';

// Les liens viennent de flux quelconques : seuls les liens http(s) sont ouverts
export function ouvrirLien(url) {
    if (/^https?:\/\//i.test(url || '')) Linking.openURL(url);
}
