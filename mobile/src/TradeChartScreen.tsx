import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Modal, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { WebView } from "react-native-webview";
import { fetchPage, loadPageCache, pageCacheAge, peekPageCache } from "./pageCache";
import { readStore, writeStore } from "./storage";
import { colors } from "./theme";
import { tradeChartHtml } from "./tradeChartHtml";
import type { CachedTrade } from "./tradesCache";

type Candle = { time: number; open: string; high: string; low: string; close: string; volume?: string };
type CandleBody = { symbol: string; timeframe: string; candles: Candle[] };
type ChartType = "candles" | "heikin" | "bars" | "line" | "area";
type OverlayKey = "volume" | "sma20" | "ema21" | "bollinger" | "rsi" | "macd" | "levels" | "markers" | "grid";
type Overlays = Record<OverlayKey, boolean>;

const TIMEFRAMES = [
  ["1m", "M1"],
  ["5m", "M5"],
  ["15m", "M15"],
  ["30m", "M30"],
  ["1h", "H1"],
  ["4h", "H4"],
  ["1d", "D1"],
  ["1w", "W1"],
] as const;
const STUDIES: { id: OverlayKey; label: string }[] = [
  { id: "levels", label: "SL / TP" },
  { id: "markers", label: "Entries" },
  { id: "volume", label: "Volume" },
  { id: "sma20", label: "SMA 20" },
  { id: "ema21", label: "EMA 21" },
  { id: "bollinger", label: "Bands" },
  { id: "rsi", label: "RSI" },
  { id: "macd", label: "MACD" },
  { id: "grid", label: "Grid" },
];
const PREFS_KEY = "maestro_chart_overlays";
const DEFAULT_OVERLAYS: Overlays = {
  volume: false,
  sma20: false,
  ema21: false,
  bollinger: false,
  rsi: false,
  macd: false,
  levels: true,
  markers: true,
  grid: true,
};

function candlePath(symbol: string, timeframe: string) {
  return `/api/v1/market/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}`;
}

function digitsFor(value: string) {
  const text = String(value || "");
  const dot = text.indexOf(".");
  if (dot < 0) return 2;
  return Math.min(8, Math.max(2, text.length - dot - 1));
}

function withLivePrice(candles: Candle[], price: string) {
  if (!candles.length) return candles;
  const next = Number(price);
  if (!Number.isFinite(next)) return candles;
  const last = candles[candles.length - 1];
  return [
    ...candles.slice(0, -1),
    {
      ...last,
      close: String(next),
      high: String(Math.max(Number(last.high), next)),
      low: String(Math.min(Number(last.low), next)),
    },
  ];
}

function markerTime(candles: Candle[]) {
  return candles.length ? candles[Math.max(0, candles.length - 8)].time : 0;
}

function frameLabel(timeframe: string) {
  return TIMEFRAMES.find((row) => row[0] === timeframe)?.[1] || timeframe.toUpperCase();
}

function symbolTitle(symbol: string) {
  if (/xauusd/i.test(symbol)) return "Gold vs US Dollar";
  if (/xagusd/i.test(symbol)) return "Silver vs US Dollar";
  return symbol;
}

export function prefetchTradeCharts(trades: CachedTrade[]) {
  const seen = new Set<string>();
  for (const trade of trades) {
    const path = candlePath(trade.symbol, "1h");
    if (seen.has(path)) continue;
    seen.add(path);
    if (peekPageCache(path) && pageCacheAge(path) < 15000) continue;
    loadPageCache(path)
      .then(() => {
        if (peekPageCache(path) && pageCacheAge(path) < 15000) return;
        return fetchPage(path, 30000);
      })
      .catch(() => undefined);
  }
}

export function TradeChartScreen({ trades, onClose }: { trades: CachedTrade[]; onClose: () => void }) {
  const pairs = useMemo(() => {
    const rows: { key: string; symbol: string; trades: CachedTrade[] }[] = [];
    for (const trade of trades) {
      const found = rows.find((row) => row.symbol === trade.symbol);
      if (found) found.trades.push(trade);
      else rows.push({ key: trade.symbol, symbol: trade.symbol, trades: [trade] });
    }
    return rows;
  }, [trades]);

  const [pairKey, setPairKey] = useState(pairs[0]?.key || "");
  const [timeframe, setTimeframe] = useState<(typeof TIMEFRAMES)[number][0]>("1h");
  const [chartType, setChartType] = useState<ChartType>("candles");
  const [overlays, setOverlays] = useState<Overlays>(DEFAULT_OVERLAYS);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [ready, setReady] = useState(false);
  const [prefsReady, setPrefsReady] = useState(false);
  const [fitTick, setFitTick] = useState(0);
  const [menu, setMenu] = useState<"none" | "time" | "studies" | "pairs">("none");
  const web = useRef<{ injectJavaScript: (script: string) => void } | null>(null);
  const html = useMemo(() => tradeChartHtml(), []);

  const pair = pairs.find((row) => row.key === pairKey) || pairs[0] || null;
  const livePrice = pair?.trades[0]?.current_price || "";
  const path = pair ? candlePath(pair.symbol, timeframe) : "";
  const pnl = pair ? pair.trades.reduce((sum, trade) => sum + Number(trade.floating_pl || 0), 0) : 0;
  const lot = pair ? pair.trades.reduce((sum, trade) => sum + Number(trade.lot || 0), 0) : 0;
  const side = pair?.trades[0]?.direction || "";

  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      if (menu !== "none") {
        setMenu("none");
        return true;
      }
      onClose();
      return true;
    });
    return () => sub.remove();
  }, [menu, onClose]);

  useEffect(() => {
    if (!pairs.length) return;
    if (!pairs.some((row) => row.key === pairKey)) setPairKey(pairs[0].key);
  }, [pairKey, pairs]);

  useEffect(() => {
    readStore(PREFS_KEY)
      .then((raw) => {
        if (!raw) return;
        const parsed = JSON.parse(raw) as Partial<Overlays> & { chartType?: ChartType; timeframe?: (typeof TIMEFRAMES)[number][0] };
        setOverlays({ ...DEFAULT_OVERLAYS, ...parsed });
        if (parsed.chartType) setChartType(parsed.chartType);
        if (parsed.timeframe && TIMEFRAMES.some((row) => row[0] === parsed.timeframe)) setTimeframe(parsed.timeframe);
      })
      .catch(() => undefined)
      .finally(() => setPrefsReady(true));
  }, []);

  useEffect(() => {
    if (!prefsReady) return;
    writeStore(PREFS_KEY, JSON.stringify({ ...overlays, chartType, timeframe })).catch(() => undefined);
  }, [chartType, overlays, prefsReady, timeframe]);

  useEffect(() => {
    if (!path) {
      setCandles([]);
      setLoading(false);
      return;
    }
    let stopped = false;
    const cached = peekPageCache<CandleBody>(path);
    if (cached?.candles?.length) {
      setCandles(cached.candles);
      setLoading(false);
    } else {
      setCandles([]);
      setLoading(true);
    }
    loadPageCache<CandleBody>(path)
      .then((stored) => {
        if (stopped || !stored?.candles?.length) return;
        setCandles(stored.candles);
        setLoading(false);
      })
      .catch(() => undefined);

    async function pull() {
      try {
        const body = await fetchPage<CandleBody>(path, 30000);
        if (stopped) return;
        if (body.timeframe && body.timeframe !== timeframe) return;
        setCandles(body.candles || []);
        setError("");
      } catch (err) {
        if (!stopped && !peekPageCache<CandleBody>(path)?.candles?.length) {
          setError(err instanceof Error ? err.message : "Market candles are not available");
        }
      } finally {
        if (!stopped) setLoading(false);
      }
    }
    pull();
    const timer = setInterval(pull, 15000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [path, timeframe]);

  const liveCandles = useMemo(() => withLivePrice(candles, livePrice), [candles, livePrice]);
  const digits = digitsFor(livePrice || liveCandles[liveCandles.length - 1]?.close || "0.00");

  const payload = useMemo(() => {
    if (!pair) return null;
    const levels = [
      ...pair.trades.flatMap((trade, index) => {
        const tag = pair.trades.length > 1 ? ` ${index + 1}` : "";
        return [
          { price: trade.entry, title: `Entry${tag}`, color: "#4C8DFF", style: "solid" },
          { price: trade.stop_loss, title: `SL${tag}`, color: colors.danger, style: "solid" },
          { price: trade.take_profit, title: `TP${tag}`, color: colors.good, style: "dashed" },
        ];
      }),
      { price: livePrice, title: "", color: colors.text, style: "solid" },
    ].filter((row) => row.price && Number(row.price) > 0);
    const time = markerTime(liveCandles);
    const markers = pair.trades.map((trade) => ({
      time,
      position: trade.direction.toLowerCase() === "sell" ? "aboveBar" : "belowBar",
      color: trade.direction.toLowerCase() === "sell" ? colors.danger : colors.good,
      shape: trade.direction.toLowerCase() === "sell" ? "arrowDown" : "arrowUp",
      text: `${trade.direction} ${trade.lot}`,
    }));
    return {
      candles: liveCandles,
      chartType,
      overlays: { ...overlays, magnet: true, watermark: false, log: false },
      levels,
      markers,
      symbol: pair.symbol,
      timeframe,
      digits,
      fit: fitTick,
      legend: `${pair.symbol} · ${frameLabel(timeframe)}`,
    };
  }, [chartType, digits, fitTick, liveCandles, livePrice, overlays, pair, timeframe]);

  useEffect(() => {
    if (!ready || !payload) return;
    web.current?.injectJavaScript(`window.maestroChart && window.maestroChart.setState(${JSON.stringify(payload)}); true;`);
  }, [payload, ready]);

  if (!pair) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.background, padding: 16, gap: 12 }}>
        <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Close chart" style={{ minHeight: 48, justifyContent: "center" }}>
          <Ionicons name="chevron-back" size={26} color={colors.primary} />
        </Pressable>
        <Text style={{ color: colors.muted, fontSize: 16 }}>Open a trade to chart that pair.</Text>
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: 4, minHeight: 52 }}>
        <IconButton icon="chevron-back" label="Close chart" onPress={onClose} />
        <Pressable
          onPress={() => setMenu("pairs")}
          accessibilityRole="button"
          accessibilityLabel="Choose pair"
          style={{ flex: 1, minHeight: 48, justifyContent: "center", paddingHorizontal: 4 }}
        >
          <Text style={{ color: colors.text, fontSize: 16, fontWeight: "700" }}>
            {pair.symbol} · {frameLabel(timeframe)}
          </Text>
          <Text style={{ color: colors.muted, fontSize: 12 }}>{symbolTitle(pair.symbol)}</Text>
        </Pressable>
        <IconButton icon="analytics-outline" label="Studies" onPress={() => setMenu("studies")} />
        <Pressable
          onPress={() => setMenu("time")}
          accessibilityRole="button"
          accessibilityLabel="Timeframe"
          style={{
            minWidth: 48,
            minHeight: 36,
            marginRight: 6,
            paddingHorizontal: 10,
            borderRadius: 8,
            borderWidth: 1,
            borderColor: colors.primary,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Text style={{ color: colors.primary, fontWeight: "800" }}>{frameLabel(timeframe)}</Text>
        </Pressable>
        <IconButton icon="scan-outline" label="Fit chart" onPress={() => setFitTick((value) => value + 1)} />
      </View>
      {error ? <Text style={{ color: colors.danger, paddingHorizontal: 16, paddingBottom: 6 }}>{error}</Text> : null}
      <View style={{ flex: 1, backgroundColor: colors.background }}>
        <WebView
          ref={(node) => {
            web.current = node;
          }}
          originWhitelist={["*"]}
          source={{ html }}
          style={{ flex: 1, backgroundColor: colors.background }}
          javaScriptEnabled
          domStorageEnabled
          nestedScrollEnabled
          scrollEnabled={false}
          overScrollMode="never"
          setSupportMultipleWindows={false}
          onLoadEnd={() => setReady(true)}
        />
        {loading ? (
          <View pointerEvents="none" style={{ ...StyleSheet.absoluteFill, alignItems: "center", justifyContent: "center" }}>
            <ActivityIndicator color={colors.primary} />
          </View>
        ) : null}
        {livePrice ? (
          <View
            pointerEvents="none"
            style={{
              position: "absolute",
              right: 8,
              top: 28,
              backgroundColor: colors.panel,
              borderRadius: 4,
              paddingHorizontal: 6,
              paddingVertical: 2,
            }}
          >
            <Text style={{ color: colors.text, fontWeight: "700", fontSize: 12 }}>{livePrice}</Text>
          </View>
        ) : null}
      </View>
      <View style={{ flexDirection: "row", minHeight: 64, borderTopWidth: 1, borderTopColor: colors.line }}>
        <View style={{ flex: 1, backgroundColor: colors.danger, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: "#FFFFFF", fontWeight: "800", fontSize: 12 }}>SELL</Text>
          <Text style={{ color: "#FFFFFF", fontWeight: "800", fontSize: 18 }}>{livePrice || "—"}</Text>
        </View>
        <View style={{ width: 92, backgroundColor: colors.panelSoft, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: colors.muted, fontSize: 11 }}>LOT</Text>
          <Text style={{ color: colors.text, fontWeight: "800", fontSize: 16 }}>{lot ? lot.toFixed(2) : "—"}</Text>
        </View>
        <View style={{ flex: 1, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: colors.onPrimary, fontWeight: "800", fontSize: 12 }}>BUY</Text>
          <Text style={{ color: colors.onPrimary, fontWeight: "800", fontSize: 18 }}>{livePrice || "—"}</Text>
        </View>
      </View>
      <View style={{ paddingHorizontal: 16, paddingVertical: 8, backgroundColor: colors.background }}>
        <Text style={{ color: pnl >= 0 ? colors.good : colors.danger, fontWeight: "700" }}>
          {side} {lot.toFixed(2)} · {pnl.toFixed(2)}
        </Text>
      </View>

      <Modal visible={menu !== "none"} transparent animationType="fade" onRequestClose={() => setMenu("none")}>
        <Pressable style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.45)", justifyContent: "flex-end" }} onPress={() => setMenu("none")}>
          <Pressable style={{ backgroundColor: colors.panel, padding: 16, gap: 10, borderTopLeftRadius: 16, borderTopRightRadius: 16 }} onPress={() => undefined}>
            {menu === "time" ? (
              <>
                <Text style={{ color: colors.text, fontWeight: "700", fontSize: 16 }}>Timeframe</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                  {TIMEFRAMES.map(([id, label]) => (
                    <SheetChip
                      key={id}
                      label={label}
                      active={id === timeframe}
                      onPress={() => {
                        setTimeframe(id);
                        setFitTick((value) => value + 1);
                        setMenu("none");
                      }}
                    />
                  ))}
                </View>
              </>
            ) : null}
            {menu === "pairs" ? (
              <>
                <Text style={{ color: colors.text, fontWeight: "700", fontSize: 16 }}>Open pairs</Text>
                {pairs.map((row) => (
                  <SheetChip
                    key={row.key}
                    label={row.symbol}
                    active={row.key === pair.key}
                    onPress={() => {
                      setPairKey(row.key);
                      setFitTick((value) => value + 1);
                      setMenu("none");
                    }}
                  />
                ))}
              </>
            ) : null}
            {menu === "studies" ? (
              <>
                <Text style={{ color: colors.text, fontWeight: "700", fontSize: 16 }}>Studies</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                  {(["candles", "heikin", "bars", "line", "area"] as ChartType[]).map((id) => (
                    <SheetChip key={id} label={id} active={chartType === id} onPress={() => setChartType(id)} />
                  ))}
                </View>
                <ScrollView style={{ maxHeight: 240 }}>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                    {STUDIES.map((row) => (
                      <SheetChip
                        key={row.id}
                        label={row.label}
                        active={overlays[row.id]}
                        onPress={() => setOverlays((current) => ({ ...current, [row.id]: !current[row.id] }))}
                      />
                    ))}
                  </View>
                </ScrollView>
              </>
            ) : null}
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
}

function IconButton({ icon, label, onPress }: { icon: keyof typeof Ionicons.glyphMap; label: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={8}
      style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
    >
      <Ionicons name={icon} size={22} color={colors.primary} />
    </Pressable>
  );
}

function SheetChip({ label, active, onPress }: { label: string; active: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={{
        minHeight: 48,
        paddingHorizontal: 14,
        borderRadius: 12,
        borderWidth: 1,
        borderColor: active ? colors.primary : colors.line,
        backgroundColor: active ? colors.primary : colors.panelSoft,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Text style={{ color: active ? colors.onPrimary : colors.text, fontWeight: "700" }}>{label}</Text>
    </Pressable>
  );
}
