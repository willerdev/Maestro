import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ActivityIndicator, BackHandler, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { WebView } from "react-native-webview";
import { fetchPage, loadPageCache, pageCacheAge, peekPageCache } from "./pageCache";
import { readStore, writeStore } from "./storage";
import { colors } from "./theme";
import { ErrorText, Muted } from "./ui";
import { tradeChartHtml } from "./tradeChartHtml";
import type { CachedTrade } from "./tradesCache";

type Candle = { time: number; open: string; high: string; low: string; close: string; volume?: string };
type CandleBody = { symbol: string; timeframe: string; candles: Candle[] };
type ChartType = "candles" | "heikin" | "bars" | "line" | "area";
type OverlayKey =
  | "volume"
  | "sma20"
  | "sma50"
  | "ema9"
  | "ema21"
  | "bollinger"
  | "vwap"
  | "rsi"
  | "macd"
  | "levels"
  | "markers"
  | "grid"
  | "log"
  | "magnet"
  | "watermark";

type Overlays = Record<OverlayKey, boolean>;

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"] as const;
const CHART_TYPES: { id: ChartType; label: string }[] = [
  { id: "candles", label: "Candles" },
  { id: "heikin", label: "Heikin" },
  { id: "bars", label: "Bars" },
  { id: "line", label: "Line" },
  { id: "area", label: "Area" },
];
const OVERLAYS: { id: OverlayKey; label: string }[] = [
  { id: "levels", label: "SL / TP" },
  { id: "markers", label: "Entries" },
  { id: "volume", label: "Volume" },
  { id: "sma20", label: "SMA 20" },
  { id: "sma50", label: "SMA 50" },
  { id: "ema9", label: "EMA 9" },
  { id: "ema21", label: "EMA 21" },
  { id: "bollinger", label: "Bands" },
  { id: "vwap", label: "VWAP" },
  { id: "rsi", label: "RSI" },
  { id: "macd", label: "MACD" },
  { id: "grid", label: "Grid" },
  { id: "log", label: "Log" },
  { id: "magnet", label: "Magnet" },
  { id: "watermark", label: "Mark" },
];
const PREFS_KEY = "maestro_chart_overlays";
const DEFAULT_OVERLAYS: Overlays = {
  volume: true,
  sma20: true,
  sma50: false,
  ema9: false,
  ema21: true,
  bollinger: false,
  vwap: false,
  rsi: false,
  macd: false,
  levels: true,
  markers: true,
  grid: true,
  log: false,
  magnet: true,
  watermark: true,
};

function candlePath(accountId: string, symbol: string, timeframe: string) {
  return `/api/v1/accounts/${accountId}/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}`;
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

export function prefetchTradeCharts(trades: CachedTrade[]) {
  const seen = new Set<string>();
  for (const trade of trades) {
    const path = candlePath(trade.account_id, trade.symbol, "15m");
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

export function TradeChartScreen({
  trades,
  onClose,
}: {
  trades: CachedTrade[];
  onClose: () => void;
}) {
  const pairs = useMemo(() => {
    const rows: { key: string; accountId: string; symbol: string; trades: CachedTrade[] }[] = [];
    for (const trade of trades) {
      const key = `${trade.account_id}:${trade.symbol}`;
      const found = rows.find((row) => row.key === key);
      if (found) found.trades.push(trade);
      else rows.push({ key, accountId: trade.account_id, symbol: trade.symbol, trades: [trade] });
    }
    return rows;
  }, [trades]);

  const [pairKey, setPairKey] = useState(pairs[0]?.key || "");
  const [timeframe, setTimeframe] = useState<(typeof TIMEFRAMES)[number]>("15m");
  const [chartType, setChartType] = useState<ChartType>("candles");
  const [overlays, setOverlays] = useState<Overlays>(DEFAULT_OVERLAYS);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [ready, setReady] = useState(false);
  const [prefsReady, setPrefsReady] = useState(false);
  const [fitTick, setFitTick] = useState(0);
  const [studiesOpen, setStudiesOpen] = useState(false);
  const web = useRef<{ injectJavaScript: (script: string) => void } | null>(null);
  const html = useMemo(() => tradeChartHtml(), []);

  const pair = pairs.find((row) => row.key === pairKey) || pairs[0] || null;
  const livePrice = pair?.trades[0]?.current_price || "";
  const path = pair ? candlePath(pair.accountId, pair.symbol, timeframe) : "";

  useEffect(() => {
    if (!pair) return;
    for (const frame of TIMEFRAMES) {
      const next = candlePath(pair.accountId, pair.symbol, frame);
      if (peekPageCache(next) && pageCacheAge(next) < 15000) continue;
      loadPageCache(next)
        .then(() => fetchPage(next, 30000))
        .catch(() => undefined);
    }
  }, [pair?.accountId, pair?.symbol]);

  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      onClose();
      return true;
    });
    return () => sub.remove();
  }, [onClose]);

  useEffect(() => {
    if (!pairs.length) return;
    if (!pairs.some((row) => row.key === pairKey)) setPairKey(pairs[0].key);
  }, [pairKey, pairs]);

  useEffect(() => {
    readStore(PREFS_KEY)
      .then((raw) => {
        if (!raw) return;
        const parsed = JSON.parse(raw) as Partial<Overlays> & { chartType?: ChartType; timeframe?: (typeof TIMEFRAMES)[number] };
        setOverlays({ ...DEFAULT_OVERLAYS, ...parsed });
        if (parsed.chartType) setChartType(parsed.chartType);
        if (parsed.timeframe && TIMEFRAMES.includes(parsed.timeframe)) setTimeframe(parsed.timeframe);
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
          setError(err instanceof Error ? err.message : "Broker candles are not available");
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
          { price: trade.entry, title: `Entry${tag}`, color: colors.primary, style: "solid" },
          { price: trade.stop_loss, title: `SL${tag}`, color: colors.danger, style: "dashed" },
          { price: trade.take_profit, title: `TP${tag}`, color: colors.good, style: "dashed" },
        ];
      }),
      { price: livePrice, title: "Last", color: colors.text, style: "solid" },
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
      overlays,
      levels,
      markers,
      symbol: pair.symbol,
      timeframe,
      digits,
      fit: fitTick,
      legend: livePrice ? `${pair.symbol}  ${livePrice}` : pair.symbol,
    };
  }, [chartType, digits, fitTick, liveCandles, livePrice, overlays, pair, timeframe]);

  useEffect(() => {
    if (!ready || !payload) return;
    web.current?.injectJavaScript(`window.maestroChart && window.maestroChart.setState(${JSON.stringify(payload)}); true;`);
  }, [payload, ready]);

  function toggle(key: OverlayKey) {
    setOverlays((current) => ({ ...current, [key]: !current[key] }));
  }

  if (!pair) {
    return (
      <View style={{ flex: 1, backgroundColor: colors.background, padding: 16, gap: 12 }}>
        <Header title="Chart" onClose={onClose} />
        <Muted>Open a trade to chart that pair with stop loss and take profit.</Muted>
      </View>
    );
  }

  const pnl = pair.trades.reduce((sum, trade) => sum + Number(trade.floating_pl || 0), 0);

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <View style={{ paddingHorizontal: 12, paddingTop: 8, gap: 8 }}>
        <Header title={pair.symbol} onClose={onClose} price={livePrice} pnl={pnl} />
        {pairs.length > 1 ? (
          <ChipRow>
            {pairs.map((row) => (
              <Chip key={row.key} label={row.symbol} active={row.key === pair.key} onPress={() => setPairKey(row.key)} />
            ))}
          </ChipRow>
        ) : null}
        <ChipRow>
          {TIMEFRAMES.map((frame) => (
            <Chip
              key={frame}
              label={frame}
              active={frame === timeframe}
              onPress={() => {
                setTimeframe(frame);
                setFitTick((value) => value + 1);
              }}
            />
          ))}
        </ChipRow>
        <ChipRow>
          {CHART_TYPES.map((row) => (
            <Chip key={row.id} label={row.label} active={row.id === chartType} onPress={() => setChartType(row.id)} />
          ))}
          <Chip label="Fit" active={false} onPress={() => setFitTick((value) => value + 1)} />
          <Chip label="Studies" active={studiesOpen} onPress={() => setStudiesOpen((value) => !value)} />
        </ChipRow>
        {studiesOpen ? (
          <ChipRow>
            {OVERLAYS.map((row) => (
              <Chip key={row.id} label={row.label} active={overlays[row.id]} onPress={() => toggle(row.id)} />
            ))}
          </ChipRow>
        ) : null}
        <ErrorText>{error}</ErrorText>
      </View>
      <View style={{ flex: 1, marginTop: 8, backgroundColor: colors.panel }}>
        <WebView
          ref={(node) => {
            web.current = node;
          }}
          originWhitelist={["*"]}
          source={{ html }}
          style={{ flex: 1, backgroundColor: colors.panel }}
          javaScriptEnabled
          domStorageEnabled
          nestedScrollEnabled
          scrollEnabled={false}
          overScrollMode="never"
          setSupportMultipleWindows={false}
          onLoadEnd={() => setReady(true)}
        />
        {loading ? (
          <View
            pointerEvents="none"
            style={{ ...StyleSheet.absoluteFill, alignItems: "center", justifyContent: "center", backgroundColor: liveCandles.length ? "transparent" : colors.panel }}
          >
            <ActivityIndicator color={colors.primary} />
          </View>
        ) : null}
      </View>
      <View style={{ paddingHorizontal: 16, paddingVertical: 8, gap: 2 }}>
        {pair.trades.map((trade) => (
          <Text key={trade.ticket} style={{ color: colors.muted, fontSize: 13 }}>
            {trade.direction} {trade.lot} · entry {trade.entry} · SL {trade.stop_loss || "—"} · TP {trade.take_profit || "—"}
          </Text>
        ))}
      </View>
    </View>
  );
}

function Header({
  title,
  onClose,
  price,
  pnl,
}: {
  title: string;
  onClose: () => void;
  price?: string;
  pnl?: number;
}) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
      <Pressable
        onPress={onClose}
        accessibilityRole="button"
        accessibilityLabel="Close chart"
        hitSlop={8}
        style={{ minWidth: 48, minHeight: 48, alignItems: "center", justifyContent: "center" }}
      >
        <Ionicons name="chevron-back" size={26} color={colors.primary} />
      </Pressable>
      <View style={{ flex: 1 }}>
        <Text style={{ color: colors.text, fontSize: 22, fontWeight: "700" }}>{title}</Text>
        {price ? <Muted>Last {price}</Muted> : null}
      </View>
      {pnl != null ? (
        <Text style={{ color: pnl >= 0 ? colors.good : colors.danger, fontWeight: "800", fontSize: 16 }}>{pnl.toFixed(2)}</Text>
      ) : null}
    </View>
  );
}

function ChipRow({ children }: { children: ReactNode }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, paddingRight: 8 }}>
      {children}
    </ScrollView>
  );
}

function Chip({ label, active, onPress }: { label: string; active: boolean; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected: active }}
      hitSlop={4}
      style={{
        minHeight: 48,
        paddingHorizontal: 12,
        borderRadius: 18,
        borderWidth: 1,
        borderColor: active ? colors.primary : colors.line,
        backgroundColor: active ? colors.primary : colors.panel,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Text style={{ color: active ? colors.onPrimary : colors.text, fontWeight: "700", fontSize: 13 }}>{label}</Text>
    </Pressable>
  );
}
