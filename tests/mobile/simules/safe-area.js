import React from "react";
export const SafeAreaProvider = ({ children }) => children;
export const SafeAreaView = ({ children, ...props }) => React.createElement("SafeAreaView", props, children);
export const useSafeAreaInsets = () => ({ top: 24, bottom: 16, left: 0, right: 0 });
