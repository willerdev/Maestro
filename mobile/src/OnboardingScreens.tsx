import { useRef, useState } from "react";
import { Dimensions, FlatList, NativeScrollEvent, NativeSyntheticEvent, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { Button } from "./ui";
import { MaestroLogoMark } from "./MaestroLogo";
import { colors } from "./theme";
import { writeStore } from "./storage";

const ONBOARDING_KEY = "maestro_onboarding_done_v1";
const WIDTH = Dimensions.get("window").width;

type Slide = {
  key: string;
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  detail: string;
  points: string[];
};

const SLIDES: Slide[] = [
  {
    key: "accounts",
    icon: "desktop-outline",
    title: "Connect MetaTrader 5",
    detail: "Link MT5 for copy trading, or open Flash Yield, Contracts, Project Coin, Pocket Option, and Investor.",
    points: [
      "Maestro already holds the MetaAPI token",
      "Copy trading uses a master and follower account",
      "Investor earning starts 24 hours after funding",
    ],
  },
  {
    key: "wallet",
    icon: "wallet-outline",
    title: "Wallet & transfers",
    detail: "Keep spot balances, deposits, and withdrawals together in one calm view.",
    points: [
      "Deposit USDT with a clear address and QR",
      "Track recent activity without scattered cards",
      "Withdraw when you are ready",
    ],
  },
  {
    key: "coin",
    icon: "flash-outline",
    title: "Mine Project Coin",
    detail: "Run the miner, watch rewards, convert PCoin to USDT, then move funds to your wallet.",
    points: [
      "Clean mining status and earnings",
      "Convert PCoin when you want cash value",
      "Plans upgrade mining speed when you need more",
    ],
  },
];

export { ONBOARDING_KEY };

export function OnboardingScreens({ onDone }: { onDone: () => void }) {
  const list = useRef<FlatList<Slide>>(null);
  const [index, setIndex] = useState(0);
  const last = index >= SLIDES.length - 1;

  function onScroll(event: NativeSyntheticEvent<NativeScrollEvent>) {
    const next = Math.round(event.nativeEvent.contentOffset.x / WIDTH);
    if (next !== index && next >= 0 && next < SLIDES.length) setIndex(next);
  }

  async function finish() {
    await writeStore(ONBOARDING_KEY, "1");
    onDone();
  }

  function next() {
    if (last) {
      finish();
      return;
    }
    list.current?.scrollToIndex({ index: index + 1, animated: true });
    setIndex(index + 1);
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <View style={{ paddingTop: 24, paddingHorizontal: 20, flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <MaestroLogoMark size={28} />
          <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 18 }}>Maestro</Text>
        </View>
        <Button label="Skip" tone="ghost" block={false} onPress={finish} />
      </View>

      <FlatList
        ref={list}
        data={SLIDES}
        keyExtractor={(item) => item.key}
        horizontal
        pagingEnabled
        showsHorizontalScrollIndicator={false}
        onScroll={onScroll}
        scrollEventThrottle={16}
        renderItem={({ item }) => (
          <View style={{ width: WIDTH, paddingHorizontal: 24, paddingTop: 28, gap: 20 }}>
            <View
              style={{
                width: 72,
                height: 72,
                borderRadius: 20,
                backgroundColor: colors.surfaceContainer,
                borderWidth: 1,
                borderColor: colors.outlineVariant,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Ionicons name={item.icon} size={34} color={colors.primary} />
            </View>
            <Text style={{ color: colors.onSurface, fontSize: 30, fontWeight: "700", letterSpacing: -0.5 }}>{item.title}</Text>
            <Text style={{ color: colors.onSurfaceVariant, fontSize: 17, lineHeight: 26 }}>{item.detail}</Text>
            <View style={{ gap: 12, marginTop: 8 }}>
              {item.points.map((point) => (
                <View key={point} style={{ flexDirection: "row", gap: 12, alignItems: "flex-start" }}>
                  <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.primary, marginTop: 7 }} />
                  <Text style={{ color: colors.onSurface, fontSize: 16, lineHeight: 24, flex: 1 }}>{point}</Text>
                </View>
              ))}
            </View>
          </View>
        )}
      />

      <View style={{ paddingHorizontal: 24, paddingBottom: 28, gap: 16 }}>
        <View style={{ flexDirection: "row", justifyContent: "center", gap: 8 }}>
          {SLIDES.map((slide, i) => (
            <View
              key={slide.key}
              style={{
                width: i === index ? 22 : 8,
                height: 8,
                borderRadius: 4,
                backgroundColor: i === index ? colors.primary : colors.surfaceContainerHigh,
              }}
            />
          ))}
        </View>
        <Button label={last ? "Get started" : "Continue"} onPress={next} />
      </View>
    </View>
  );
}
