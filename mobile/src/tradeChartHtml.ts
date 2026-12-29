import { colors } from "./theme";
import { LIGHTWEIGHT_CHARTS_JS } from "./vendor/lightweightChartsJs";

const ENGINE = `
(function () {
  var host = document.getElementById("chart");
  var legend = document.getElementById("legend");
  var empty = document.getElementById("empty");
  var chart = null;
  var series = {};
  var priceLines = [];
  var state = null;
  var fitted = "";

  function num(value) {
    var n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function post(payload) {
    if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(payload));
  }

  function sma(values, period) {
    var out = [];
    var sum = 0;
    for (var i = 0; i < values.length; i += 1) {
      sum += values[i].close;
      if (i >= period) sum -= values[i - period].close;
      if (i >= period - 1) out.push({ time: values[i].time, value: sum / period });
    }
    return out;
  }

  function ema(values, period) {
    var out = [];
    var k = 2 / (period + 1);
    var prev = null;
    for (var i = 0; i < values.length; i += 1) {
      prev = prev == null ? values[i].close : values[i].close * k + prev * (1 - k);
      if (i >= period - 1) out.push({ time: values[i].time, value: prev });
    }
    return out;
  }

  function bollinger(values, period, mult) {
    var mid = sma(values, period);
    var upper = [];
    var lower = [];
    for (var i = period - 1; i < values.length; i += 1) {
      var mean = mid[i - (period - 1)].value;
      var variance = 0;
      for (var j = i - period + 1; j <= i; j += 1) variance += Math.pow(values[j].close - mean, 2);
      var sd = Math.sqrt(variance / period);
      upper.push({ time: values[i].time, value: mean + sd * mult });
      lower.push({ time: values[i].time, value: mean - sd * mult });
    }
    return { mid: mid, upper: upper, lower: lower };
  }

  function rsi(values, period) {
    var out = [];
    if (values.length <= period) return out;
    var gain = 0;
    var loss = 0;
    for (var i = 1; i <= period; i += 1) {
      var change = values[i].close - values[i - 1].close;
      if (change >= 0) gain += change;
      else loss -= change;
    }
    gain /= period;
    loss /= period;
    var rs = loss === 0 ? 100 : gain / loss;
    out.push({ time: values[period].time, value: 100 - 100 / (1 + rs) });
    for (var k = period + 1; k < values.length; k += 1) {
      var delta = values[k].close - values[k - 1].close;
      gain = (gain * (period - 1) + Math.max(delta, 0)) / period;
      loss = (loss * (period - 1) + Math.max(-delta, 0)) / period;
      rs = loss === 0 ? 100 : gain / loss;
      out.push({ time: values[k].time, value: 100 - 100 / (1 + rs) });
    }
    return out;
  }

  function macd(values) {
    var fast = ema(values, 12);
    var slow = ema(values, 26);
    var map = {};
    fast.forEach(function (row) { map[row.time] = row.value; });
    var line = [];
    slow.forEach(function (row) {
      if (map[row.time] == null) return;
      line.push({ time: row.time, value: map[row.time] - row.value });
    });
    var signal = ema(line.map(function (row) { return { time: row.time, close: row.value }; }), 9);
    var signalMap = {};
    signal.forEach(function (row) { signalMap[row.time] = row.value; });
    var hist = [];
    line.forEach(function (row) {
      if (signalMap[row.time] == null) return;
      var value = row.value - signalMap[row.time];
      hist.push({ time: row.time, value: value, color: value >= 0 ? "rgba(32,214,160,0.7)" : "rgba(255,92,122,0.7)" });
    });
    return { line: line, signal: signal, hist: hist };
  }

  function vwap(values) {
    var out = [];
    var pv = 0;
    var vol = 0;
    values.forEach(function (row) {
      var volume = row.volume || 1;
      pv += ((row.high + row.low + row.close) / 3) * volume;
      vol += volume;
      if (vol) out.push({ time: row.time, value: pv / vol });
    });
    return out;
  }

  function heikin(values) {
    var out = [];
    var prevOpen = null;
    var prevClose = null;
    values.forEach(function (row) {
      var close = (row.open + row.high + row.low + row.close) / 4;
      var open = prevOpen == null ? (row.open + row.close) / 2 : (prevOpen + prevClose) / 2;
      out.push({
        time: row.time,
        open: open,
        high: Math.max(row.high, open, close),
        low: Math.min(row.low, open, close),
        close: close,
        volume: row.volume,
      });
      prevOpen = open;
      prevClose = close;
    });
    return out;
  }

  function barsFrom(raw) {
    return (raw || []).map(function (row) {
      return {
        time: Number(row.time),
        open: Number(row.open),
        high: Number(row.high),
        low: Number(row.low),
        close: Number(row.close),
        volume: num(row.volume) || 0,
      };
    }).filter(function (row) {
      return Number.isFinite(row.time) && Number.isFinite(row.close);
    });
  }

  function clearLines() {
    priceLines.forEach(function (line) {
      try { series.main.removePriceLine(line); } catch (err) {}
    });
    priceLines = [];
  }

  function ensureChart() {
    if (chart) return;
    chart = LightweightCharts.createChart(host, {
      layout: { background: { type: LightweightCharts.ColorType.Solid, color: "${colors.background}" }, textColor: "${colors.muted}" },
      grid: { vertLines: { color: "rgba(92,103,125,0.35)" }, horzLines: { color: "rgba(92,103,125,0.35)" } },
      rightPriceScale: { borderColor: "${colors.line}" },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: "${colors.line}",
        rightOffset: 8,
        barSpacing: 8,
        minBarSpacing: 2,
        lockVisibleTimeRangeOnResize: false,
        shiftVisibleRangeOnNewBar: false,
      },
      crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: true,
      },
      handleScale: {
        axisPressedMouseMove: { time: true, price: true },
        axisDoubleClickReset: { time: true, price: true },
        mouseWheel: true,
        pinch: true,
      },
      kineticScroll: { touch: true, mouse: false },
    });
    chart.subscribeCrosshairMove(function (param) {
      if (!param || !param.time || !series.main) {
        legend.textContent = state && state.legend ? state.legend : "";
        return;
      }
      var point = param.seriesData.get(series.main);
      if (!point) return;
      if (point.open != null) {
        legend.textContent = "O " + point.open.toFixed(state.digits) + "  H " + point.high.toFixed(state.digits) + "  L " + point.low.toFixed(state.digits) + "  C " + point.close.toFixed(state.digits);
      } else if (point.value != null) {
        legend.textContent = point.value.toFixed(state.digits);
      }
    });
    function resize() {
      if (!chart) return;
      var width = Math.max(host.clientWidth, 1);
      var height = Math.max(host.clientHeight, 1);
      chart.applyOptions({ width: width, height: height });
    }
    window.addEventListener("resize", resize);
    if (window.ResizeObserver) new ResizeObserver(resize).observe(host);
    resize();
  }

  function visibleRange() {
    try { return chart.timeScale().getVisibleLogicalRange(); } catch (err) { return null; }
  }

  function restoreRange(range) {
    if (!range) return;
    try { chart.timeScale().setVisibleLogicalRange(range); } catch (err) {}
  }

  function resetSeries() {
    Object.keys(series).forEach(function (key) {
      try { chart.removeSeries(series[key]); } catch (err) {}
    });
    series = {};
    priceLines = [];
  }

  function addMain(type) {
    if (type === "line") {
      series.main = chart.addLineSeries({ color: "${colors.primary}", lineWidth: 2, priceLineVisible: true, lastValueVisible: true });
      return;
    }
    if (type === "area") {
      series.main = chart.addAreaSeries({
        lineColor: "${colors.primary}",
        topColor: "rgba(32,214,160,0.35)",
        bottomColor: "rgba(32,214,160,0.02)",
        lineWidth: 2,
      });
      return;
    }
    if (type === "bars") {
      series.main = chart.addBarSeries({
        upColor: "${colors.good}",
        downColor: "${colors.danger}",
        thinBars: false,
      });
      return;
    }
    series.main = chart.addCandlestickSeries({
      upColor: "${colors.good}",
      downColor: "${colors.danger}",
      borderVisible: false,
      wickUpColor: "${colors.good}",
      wickDownColor: "${colors.danger}",
    });
  }

  function setMainData(rows, type) {
    if (type === "line" || type === "area") {
      series.main.setData(rows.map(function (row) { return { time: row.time, value: row.close }; }));
      return;
    }
    series.main.setData(rows.map(function (row) {
      return { time: row.time, open: row.open, high: row.high, low: row.low, close: row.close };
    }));
  }

  function apply(next) {
    state = next || {};
    ensureChart();
    var overlays = state.overlays || {};
    var raw = barsFrom(state.candles);
    var rows = state.chartType === "heikin" ? heikin(raw) : raw;
    empty.style.display = rows.length ? "none" : "flex";
    host.style.display = rows.length ? "block" : "none";
    if (!rows.length) {
      legend.textContent = "";
      return;
    }
    resetSeries();
    addMain(state.chartType === "heikin" ? "candles" : state.chartType);
    setMainData(rows, state.chartType === "heikin" ? "candles" : state.chartType);

    var showRsi = !!overlays.rsi;
    var showMacd = !!overlays.macd;
    var bottom = showRsi && showMacd ? 0.38 : showRsi || showMacd ? 0.24 : 0.08;
    chart.priceScale("right").applyOptions({
      mode: overlays.log ? LightweightCharts.PriceScaleMode.Logarithmic : LightweightCharts.PriceScaleMode.Normal,
      scaleMargins: { top: 0.08, bottom: bottom },
    });
    chart.applyOptions({
      grid: {
        vertLines: { visible: overlays.grid !== false, color: "rgba(92,103,125,0.35)" },
        horzLines: { visible: overlays.grid !== false, color: "rgba(92,103,125,0.35)" },
      },
      crosshair: { mode: overlays.magnet ? LightweightCharts.CrosshairMode.Magnet : LightweightCharts.CrosshairMode.Normal },
      watermark: {
        visible: overlays.watermark !== false,
        text: state.symbol || "",
        color: "rgba(245,248,255,0.08)",
        fontSize: 42,
        horzAlign: "center",
        vertAlign: "center",
      },
    });

    if (overlays.volume) {
      series.volume = chart.addHistogramSeries({
        priceFormat: { type: "volume" },
        priceScaleId: "volume",
        lastValueVisible: false,
        priceLineVisible: false,
      });
      chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.82, bottom: bottom } });
      series.volume.setData(rows.map(function (row) {
        return { time: row.time, value: row.volume || 0, color: row.close >= row.open ? "rgba(32,214,160,0.35)" : "rgba(255,92,122,0.35)" };
      }));
    }
    if (overlays.sma20) {
      series.sma20 = chart.addLineSeries({ color: "#7DD3FC", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.sma20.setData(sma(rows, 20));
    }
    if (overlays.sma50) {
      series.sma50 = chart.addLineSeries({ color: "#F0B429", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.sma50.setData(sma(rows, 50));
    }
    if (overlays.ema9) {
      series.ema9 = chart.addLineSeries({ color: "#C4B5FD", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.ema9.setData(ema(rows, 9));
    }
    if (overlays.ema21) {
      series.ema21 = chart.addLineSeries({ color: "${colors.primary}", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.ema21.setData(ema(rows, 21));
    }
    if (overlays.bollinger) {
      var bands = bollinger(rows, 20, 2);
      series.bbUpper = chart.addLineSeries({ color: "rgba(151,157,172,0.9)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.bbMid = chart.addLineSeries({ color: "rgba(151,157,172,0.55)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.bbLower = chart.addLineSeries({ color: "rgba(151,157,172,0.9)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      series.bbUpper.setData(bands.upper);
      series.bbMid.setData(bands.mid);
      series.bbLower.setData(bands.lower);
    }
    if (overlays.vwap) {
      series.vwap = chart.addLineSeries({ color: "#F5F8FF", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false });
      series.vwap.setData(vwap(rows));
    }
    if (showRsi) {
      series.rsi = chart.addLineSeries({ color: "#7DD3FC", lineWidth: 1, priceScaleId: "rsi", priceLineVisible: false, lastValueVisible: true });
      chart.priceScale("rsi").applyOptions({ scaleMargins: { top: showMacd ? 0.64 : 0.78, bottom: showMacd ? 0.2 : 0.02 } });
      series.rsi.setData(rsi(rows, 14));
      series.rsi.createPriceLine({ price: 70, color: "rgba(255,92,122,0.7)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: false, title: "" });
      series.rsi.createPriceLine({ price: 30, color: "rgba(32,214,160,0.7)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: false, title: "" });
    }
    if (showMacd) {
      var macdRows = macd(rows);
      series.macdHist = chart.addHistogramSeries({ priceScaleId: "macd", lastValueVisible: false, priceLineVisible: false });
      series.macdLine = chart.addLineSeries({ color: "${colors.primary}", lineWidth: 1, priceScaleId: "macd", priceLineVisible: false, lastValueVisible: false });
      series.macdSignal = chart.addLineSeries({ color: "#F0B429", lineWidth: 1, priceScaleId: "macd", priceLineVisible: false, lastValueVisible: false });
      chart.priceScale("macd").applyOptions({ scaleMargins: { top: 0.82, bottom: 0.02 } });
      series.macdHist.setData(macdRows.hist);
      series.macdLine.setData(macdRows.line);
      series.macdSignal.setData(macdRows.signal);
    }

    if (overlays.levels !== false) {
      (state.levels || []).forEach(function (level) {
        var price = num(level.price);
        if (price == null) return;
        priceLines.push(series.main.createPriceLine({
          price: price,
          color: level.color,
          lineWidth: 1,
          lineStyle: level.style === "solid" ? LightweightCharts.LineStyle.Solid : LightweightCharts.LineStyle.Dashed,
          axisLabelVisible: true,
          title: level.title || "",
        }));
      });
    }
    if (overlays.markers !== false && series.main.setMarkers) {
      series.main.setMarkers((state.markers || []).map(function (marker) {
        return {
          time: marker.time,
          position: marker.position,
          color: marker.color,
          shape: marker.shape,
          text: marker.text,
        };
      }));
    }

    var fitKey = [state.symbol, state.timeframe, state.chartType].join(":");
    var keep = fitted === fitKey && !state.fit ? visibleRange() : null;
    chart.applyOptions({ width: Math.max(host.clientWidth, 1), height: Math.max(host.clientHeight, 1) });
    if (!keep || state.fit || fitted !== fitKey) {
      chart.timeScale().fitContent();
      fitted = fitKey;
    } else {
      restoreRange(keep);
    }
    var last = rows[rows.length - 1];
    legend.textContent = state.legend || ("O " + last.open.toFixed(state.digits) + "  H " + last.high.toFixed(state.digits) + "  L " + last.low.toFixed(state.digits) + "  C " + last.close.toFixed(state.digits));
    post({ ready: true, bars: rows.length });
  }

  window.maestroChart = { setState: apply };
  post({ boot: true });
})();
`;

export function tradeChartHtml() {
  return (
    "<!DOCTYPE html><html><head><meta charset='utf-8'/>" +
    "<meta name='viewport' content='width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no'/>" +
    "<style>html,body{margin:0;height:100%;width:100%;background:" +
    colors.background +
    ";color:" +
    colors.text +
    ";font-family:sans-serif;overflow:hidden;touch-action:none}" +
    "#wrap{display:flex;flex-direction:column;height:100%;width:100%}" +
    "#legend{flex:0 0 22px;padding:4px 10px 0;font-size:11px;color:" +
    colors.muted +
    ";white-space:nowrap;overflow:hidden}" +
    "#chart{flex:1 1 auto;min-height:0;width:100%}" +
    "#empty{display:none;flex:1;align-items:center;justify-content:center;color:" +
    colors.muted +
    ";font-size:14px}</style></head><body><div id='wrap'>" +
    "<div id='legend'></div><div id='chart'></div><div id='empty'>Waiting for market candles.</div></div>" +
    "<script>" +
    LIGHTWEIGHT_CHARTS_JS +
    "</script><script>" +
    ENGINE +
    "</script></body></html>"
  );
}
