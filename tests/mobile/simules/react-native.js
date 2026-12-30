import React, { forwardRef, useImperativeHandle } from "react";
import { vi } from "vitest";

const hote = (nom) => ({ children, ...props }) => React.createElement(nom, props, children);
export const View = hote("View");
export const Text = hote("Text");
export const TouchableOpacity = hote("TouchableOpacity");
export const ActivityIndicator = hote("ActivityIndicator");
export const RefreshControl = hote("RefreshControl");
export const Modal = ({ visible, children, ...props }) =>
    React.createElement("Modal", { visible, ...props }, visible ? children : null);
export const StyleSheet = { create: (s) => s };

export const defilement = { scrollToIndex: vi.fn(), scrollToEnd: vi.fn(), scrollToOffset: vi.fn() };

const element = (C) => (!C ? null : React.isValidElement(C) ? C : React.createElement(C));

export const FlatList = forwardRef((props, ref) => {
    useImperativeHandle(ref, () => defilement);
    const { data = [], renderItem, keyExtractor, ListHeaderComponent, ListFooterComponent,
        ListEmptyComponent, ItemSeparatorComponent } = props;
    return React.createElement("FlatList", props,
        element(ListHeaderComponent),
        data.map((item, index) => React.createElement(React.Fragment, { key: keyExtractor(item, index) },
            index > 0 ? element(ItemSeparatorComponent) : null, renderItem({ item, index }))),
        data.length ? null : element(ListEmptyComponent),
        element(ListFooterComponent));
});

const ecouteurs = { AppState: new Set(), BackHandler: new Set() };
const abonner = (cle) => (_, fonction) => {
    ecouteurs[cle].add(fonction);
    return { remove: () => ecouteurs[cle].delete(fonction) };
};
export const AppState = { addEventListener: abonner("AppState") };
export const BackHandler = { addEventListener: abonner("BackHandler") };
export const Linking = { openURL: vi.fn(async () => {}) };

export const emettreEtat = (etat) => [...ecouteurs.AppState].forEach((f) => f(etat));
export const retourAndroid = () => [...ecouteurs.BackHandler].map((f) => f());

export function reinitialiser() {
    ecouteurs.AppState.clear();
    ecouteurs.BackHandler.clear();
    Linking.openURL.mockClear();
    Object.values(defilement).forEach((f) => f.mockClear());
}
