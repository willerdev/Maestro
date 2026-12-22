import { useEffect, useRef } from "react";
import { AccessibilityInfo, Animated, Text, View } from "react-native";
import { MaestroLogoImage } from "./MaestroLogo";
import { colors } from "./theme";

/** Branded splash shown while the app boots. */
export function SplashScreen() {
  const fade = useRef(new Animated.Value(0)).current;
  const rise = useRef(new Animated.Value(16)).current;
  const pulse = useRef(new Animated.Value(1)).current;

  useEffect(() => {
    let loop: Animated.CompositeAnimation | null = null;
    AccessibilityInfo.isReduceMotionEnabled().then((reduce) => {
      if (reduce) {
        fade.setValue(1);
        rise.setValue(0);
        return;
      }
      Animated.parallel([
        Animated.timing(fade, { toValue: 1, duration: 480, useNativeDriver: true }),
        Animated.timing(rise, { toValue: 0, duration: 480, useNativeDriver: true }),
      ]).start();
      loop = Animated.loop(
        Animated.sequence([
          Animated.timing(pulse, { toValue: 1.05, duration: 900, useNativeDriver: true }),
          Animated.timing(pulse, { toValue: 1, duration: 900, useNativeDriver: true }),
        ]),
      );
      loop.start();
    });
    return () => loop?.stop();
  }, [fade, pulse, rise]);

  return (
    <View
      style={{ flex: 1, backgroundColor: colors.background, alignItems: "center", justifyContent: "center", padding: 24 }}
      accessibilityLabel="Maestro loading"
    >
      <View
        style={{
          position: "absolute",
          top: 0,
          right: 0,
          bottom: 0,
          left: 0,
          backgroundColor: colors.surfaceContainer,
          opacity: 0.35,
        }}
      />
      <Animated.View style={{ opacity: fade, transform: [{ translateY: rise }, { scale: pulse }], alignItems: "center", gap: 16 }}>
        <MaestroLogoImage size={96} />
        <Text style={{ color: colors.onSurface, fontSize: 32, fontWeight: "700", letterSpacing: -0.4 }}>Maestro</Text>
        <Text style={{ color: colors.onSurfaceVariant, fontSize: 16, textAlign: "center", lineHeight: 24 }}>
          Trading, wallet, and Project Coin in one place
        </Text>
      </Animated.View>
    </View>
  );
}
