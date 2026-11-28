/* Offline SVG charts. Statistics and pointer values use the original observations. */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const DAY = 86400000;
  const primary = "var(--brand)";
  const axisFormat = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
  let chartId = 0;

  function svgElement(name, attributes, text) {
    const element = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attributes))
      element.setAttribute(key, value);
    if (text !== undefined) element.textContent = text;
    return element;
  }
  function frame(host, title, height, left) {
    const width = Math.max(160, Math.round(host.getBoundingClientRect().width));
    const svg = svgElement("svg", {
      viewBox: "0 0 " + width + " " + height,
      role: "img",
      "aria-label": title,
    });
    svg.append(svgElement("title", {}, title));
    host.replaceChildren(svg);
    return {
      svg,
      width,
      height,
      left,
      right: width - 12,
      top: 13,
      bottom: height - 26,
    };
  }
  function empty(host, reason) {
    const box = document.createElement("div");
    box.className = "empty";
    box.textContent = reason;
    host.replaceChildren(box);
  }
  function bounds(min, max, zero) {
    if (zero) {
      min = Math.min(min, 0);
      max = Math.max(max, 0);
    }
    const span = max - min || Math.abs(max) * 0.15 || 0.02;
    // Avoid asking for multiple ticks within one representable value.
    const rough = Math.max(span / 4, Math.max(Math.abs(min), Math.abs(max)) * Number.EPSILON, Number.MIN_VALUE);
    const power = Math.pow(10, Math.floor(Math.log10(rough))) || Number.MIN_VALUE;
    const step = [1, 2, 2.5, 5, 10].find((n) => n * power >= rough) * power;
    const first = Math.floor(min / step);
    const last = Math.max(first + 1, Math.ceil(max / step));
    const ticks = [];
    for (let i = first; i <= last; i++) ticks.push(i === 0 ? 0 : i * step);
    return { lo: ticks[0], hi: ticks.at(-1), step, ticks };
  }
  // Atlas formatters use English numbers. Keep their unit, sign and compact suffix.
  // The grid interval determines the precision. Observation formatters still receive raw data.
  const compactDivisors = {K: 1e3, M: 1e6, B: 1e9, T: 1e12};
  function tickLabels(scale, format) {
    return scale.ticks.map(tick => {
      const label = String(format(tick));
      if (!scale.step || tick === 0) return label;
      return label.replace(/(\d[\d,]*(?:\.\d+)?(?:[eE][+-]?\d+)?)([KMBT]\b)?/, (match, number, suffix) => {
        const multiplier = (label.includes("%") ? 100 : 1) / (compactDivisors[suffix] || 1);
        const value = Math.abs(tick) * multiplier;
        // All linear intervals have mantissas of 1, 2, 2.5 or 5.
        const [mantissa, exponent] = (scale.step * multiplier).toExponential(1).split("e");
        const places = Math.max(0, Number(!mantissa.endsWith(".0")) - Number(exponent));
        let text;
        if (places > 20) {
          const digits = Math.max(0, Math.min(16, Math.floor(Math.log10(value)) + places));
          text = value.toExponential(digits);
        } else {
          text = value.toLocaleString("en-US", {maximumFractionDigits: places});
        }
        return Number(number.replaceAll(",", "")) === Number(text.replaceAll(",", ""))
          ? match : text + (suffix || "");
      });
    });
  }

  function axisLeft(f, labels, minimum) {
    const group = svgElement("g", {});
    for (const label of labels) group.append(svgElement("text", {}, label));
    f.svg.append(group);
    const width = group.getBBox().width;
    group.remove();
    return Math.max(minimum, Math.ceil(width) + 10);
  }

  function grid(f, scale, labels, side = "left") {
    const project = scale.project || ((value) => value);
    const ceiling = project(scale.hi);
    const span = ceiling - project(scale.lo);
    const y = (value) =>
      f.top + ((ceiling - project(value)) / span) * (f.bottom - f.top);
    for (const [i, tick] of scale.ticks.entries()) {
      const pos = y(tick);
      if (side === "right") {
        f.svg.append(svgElement("line", {x1:f.right, x2:f.right + 4, y1:pos, y2:pos, stroke:"var(--muted)"}),
          svgElement("text", {x:f.right + 8, y:pos + 3, "text-anchor":"start", "data-axis":"right"}, labels[i]));
        continue;
      }
      f.svg.append(
        svgElement("line", {
          x1: f.left,
          x2: f.right,
          y1: pos,
          y2: pos,
          class: tick === 0 ? "plot-zero" : "plot-grid",
          stroke: "var(--grid)",
          "stroke-dasharray": tick ? "3 4" : "none",
        }),
      );
      f.svg.append(
        svgElement(
          "text",
          { x: f.left - 8, y: pos + 3, "text-anchor": "end" },
          labels[i],
        ),
      );
    }
    return y;
  }
  function timeTicks(f, min, max, x) {
    const span = max - min;
    const target = span / Math.max(1, Math.min(9, (f.right - f.left) / 72));
    const minute = 60000, hour = 60 * minute;
    const intervals = [1, 2, 5, 10, 20, 50, 100, 250, 500, 1000, 5000, 15000, 30000,
      minute, 5 * minute, 15 * minute, 30 * minute, hour, 3 * hour, 6 * hour, 12 * hour,
      DAY, 2 * DAY, 7 * DAY, 14 * DAY];
    const step = intervals.find(value => value >= target);
    const ticks = [];
    let options;
    if (step) {
      // Monday is four days after the Unix epoch.
      const offset = step >= 7 * DAY ? 4 * DAY : 0;
      for (let t = offset + Math.ceil((min - offset) / step) * step; t <= max; t += step) ticks.push(t);
      options = step >= DAY ? {month: "short", day: "numeric"} : {hour: "2-digit", minute: "2-digit"};
      if (step < DAY) options.timeZoneName = "short";
      if (step < minute) options.second = "2-digit";
      if (step < 1000) options.fractionalSecondDigits = 3;
      if (step < DAY && Math.floor(min / DAY) !== Math.floor(max / DAY)) {
        options.day = "2-digit";
        options.month = "short";
      }
    } else {
      const months = [1, 3, 6, 12, 24, 60, 120].find(n => n * 30.44 * DAY >= target)
        || 120 * Math.ceil(target / (3652.5 * DAY));
      const date = new Date(min);
      const index = date.getUTCFullYear() * 12 + date.getUTCMonth();
      date.setUTCHours(0, 0, 0, 0);
      date.setUTCFullYear(0, Math.floor(index / months) * months, 1);
      for (; date.getTime() <= max; date.setUTCMonth(date.getUTCMonth() + months)) {
        if (date.getTime() >= min) ticks.push(date.getTime());
      }
      options = months >= 12 ? {year: "numeric"} : {month: "short", year: "2-digit"};
    }
    if (!span) {
      options = min % DAY === 0 ? {day: "numeric", month: "short", year: "numeric"}
        : {...options, day: "numeric", month: "short", year: "numeric"};
    }
    if (!ticks.length) ticks.push(min);
    const formatter = new Intl.DateTimeFormat("en-GB", {...options, hourCycle: "h23", timeZone: "UTC"});
    let lastEdge = -Infinity;
    for (const t of ticks) {
      const px = x(t);
      const label = svgElement("text", {class: "time-label", y: f.height - 5}, formatter.format(t));
      f.svg.append(label);
      const width = label.getComputedTextLength();
      const left = Math.max(0, Math.min(f.width - width, px - width / 2));
      if (left < lastEdge + 6) { label.remove(); continue; }
      label.setAttribute("x", left);
      lastEdge = left + width;
      f.svg.append(svgElement("line", {class: "time-notch", x1: px, x2: px,
        y1: f.bottom + 2, y2: f.bottom + 6}));
    }
  }

  // Retain both extrema in every horizontal pixel bucket and the endpoints of each run.
  function runs(times, values, x, gapLimit, start = 0, end = values.length) {
    const result = [];
    let run = [],
      bucket = -Infinity,
      first = 0,
      last = 0,
      low = 0,
      high = 0,
      active = false;
    function flush() {
      if (!active) return;
      const indices = Array.from(new Set([first, low, high, last])).sort(
        (a, b) => a - b,
      );
      run.push(...indices);
      active = false;
    }
    function endRun() {
      flush();
      if (run.length) result.push(run);
      run = [];
    }
    for (let i = start; i < end; i++) {
      if (!Number.isFinite(values[i])) {
        endRun();
        continue;
      }
      if (i > 0 && gapLimit && times[i] - times[i - 1] > gapLimit) endRun();
      const column = Math.floor(x(times[i]));
      if (!active || column !== bucket) {
        flush();
        first = last = low = high = i;
        bucket = column;
        active = true;
      } else {
        last = i;
        if (values[i] < values[low]) low = i;
        if (values[i] > values[high]) high = i;
      }
    }
    endRun();
    return result;
  }
  // Search the source clock in place. Histories can have different clocks and missing values.
  function boundary(times, t, after = false) {
    let lo = 0, hi = times.length;
    while (lo < hi) {
      const i = lo + Math.floor((hi - lo) / 2);
      if (after ? times[i] <= t : times[i] < t) lo = i + 1;
      else hi = i;
    }
    return lo;
  }

  function timeStamp(time) {
    return new Date(time).toISOString().replace("T", " ").replace(/ 00:00:00\.000Z$/, " UTC")
      .replace(/(\.000)?Z$/, " UTC");
  }

  function timelineGroup() {
    const members = new Map();
    let first = Infinity, last = -Infinity, window = null;
    let at = null, source = null, pinned = false;
    function notify() {
      const stamp = at === null ? "" : timeStamp(at);
      for (const [host, chart] of members) chart.read(at, stamp, source === host, pinned, !!window);
    }
    function select(time, host, pin = false) {
      if (at === time && source === host && pinned === pin) return;
      at = time;
      source = host;
      pinned = pin;
      notify();
    }
    function range(a, b) {
      a = Math.max(first, Math.round(a));
      b = Math.min(last, Math.round(b));
      if (a >= b) return;
      const full = a === first && b === last;
      if (full ? !window : window?.[0] === a && window[1] === b) return;
      window = full ? null : [a, b];
      if (at < a || at > b) { at = null; source = null; pinned = false; }
      for (const chart of members.values()) chart.draw(a, b);
      notify();
    }
    return {
      include(series) {
        for (const s of series) if (s.times.length) {
          first = Math.min(first, s.times[0]);
          last = Math.max(last, s.times.at(-1));
        }
      },
      mount(host, chart) {
        members.set(host, chart);
        chart.draw(...(window || [first, last]));
        chart.read(at, at === null ? "" : timeStamp(at), source === host, pinned, !!window);
      },
      get zoomed() { return window !== null; },
      get at() { return at; },
      get pinned() { return pinned; },
      select, range,
      reveal(host, time) {
        if (!members.has(host)) return;
        if (window && (time < window[0] || time > window[1])) range(first, last);
        select(time, host, true);
        host.focus();
      },
      clear() { select(null, null); },
      leave(host) { if (!pinned && source === host) select(null, null); },
      zoom(factor, anchor) {
        if (last <= first) return;
        const [a, b] = window || [first, last];
        const center = Math.max(a, Math.min(b, anchor ?? at ?? (a + b) / 2));
        const span = Math.max(1, Math.min(last - first, (b - a) / factor));
        const start = Math.max(first, Math.min(last - span, center - (center - a) / (b - a) * span));
        range(start, start + span);
      },
      reset() { select(null, null); range(first, last); },
    };
  }

  function button(label, action, visibleLabel = label) {
    const el = document.createElement("button");
    el.type = "button";
    el.setAttribute("aria-label", label);
    el.title = label;
    el.textContent = visibleLabel;
    el.onclick = action;
    return el;
  }
  function tooltip(host, f) {
    const tip = document.createElement("div");
    tip.className = "chart-tip";
    tip.hidden = true;
    host.append(tip);
    function show(x, heading, rows) {
      const title = document.createElement("strong");
      title.textContent = heading;
      tip.replaceChildren(title);
      for (const row of rows) {
        const line = document.createElement("span");
        line.textContent = row;
        tip.append(line);
      }
      tip.hidden = false;
      tip.style.left =
        Math.max(2, Math.min(f.width - tip.offsetWidth - 2,
          x + 12 + tip.offsetWidth <= f.width ? x + 12 : x - tip.offsetWidth - 12)) + "px";
      tip.style.top = "8px";
    }
    return {
      show,
      hide: () => {
        tip.hidden = true;
      },
    };
  }
  function line(host, series, options = {}) {
    if (!host) return;
    const format = options.format || ((n) => axisFormat.format(n));
    const seriesWithData = series.filter(
      (s) => !s.detailOnly && s.times.length && s.values.some(Number.isFinite),
    );
    if (!seriesWithData.length) {
      empty(
        host,
        options.empty || "This period has too few observations for this chart.",
      );
      return;
    }
    const group = options.group || timelineGroup();
    if (!options.group) group.include(seriesWithData);
    const f = frame(host, options.title || "Time series", options.height || 235, 30);
    const plot = svgElement("g", {});
    f.svg.append(plot);
    let project;
    function draw(tMin, tMax) {
      project = {};
      plot.replaceChildren();
      const limits = {left:[Infinity, -Infinity], right:[Infinity, -Infinity]};
      for (const s of seriesWithData) {
        const limit = limits[s.axis || "left"];
        const start = boundary(s.times, tMin), end = boundary(s.times, tMax, true);
        for (let i = start; i < end; i++) {
          const value = s.values[i];
          if (!Number.isFinite(value)) continue;
          limit[0] = Math.min(limit[0], value);
          limit[1] = Math.max(limit[1], value);
        }
      }
      const frame = {...f, svg: plot};
      if (limits.left[0] === Infinity && limits.right[0] === Infinity) {
        timeTicks(frame, tMin, tMax, x);
        plot.append(svgElement("text", {x: (f.left + f.right) / 2, y: f.height / 2, "text-anchor":"middle"},
          "No recorded values in this window"));
        return;
      }
      const axes = {};
      for (const side of ["left", "right"]) {
        const [low, high] = limits[side];
        if (low === Infinity) continue;
        const scale = bounds(low, high, options.zero);
        const labels = tickLabels(scale, side === "right" ? options.rightFormat : format);
        axes[side] = {scale, labels};
        const gutter = axisLeft(f, labels, 30);
        if (side === "left") f.left = frame.left = gutter;
        else f.right = frame.right = f.width - gutter;
      }
      for (const [side, axis] of Object.entries(axes))
        project[side] = grid(frame, axis.scale, axis.labels, side);
      timeTicks(frame, tMin, tMax, x);
      for (const s of seriesWithData) {
        const y = project[s.axis || "left"];
        if (!y) continue;
        const color = s.color || primary;
        let gradient;
        if (s.area) {
          const id = "area-" + ++chartId;
          gradient = svgElement("linearGradient", {
            id,
            x1: "0",
            x2: "0",
            y1: "0",
            y2: "1",
          });
          gradient.append(
            svgElement("stop", {
              offset: "0%",
              "stop-color": color,
              "stop-opacity": s.area === "under" ? 0.015 : 0.29,
            }),
            svgElement("stop", {
              offset: "100%",
              "stop-color": color,
              "stop-opacity": s.area === "under" ? 0.27 : 0.015,
            }),
          );
          const defs = svgElement("defs", {});
          defs.append(gradient);
          plot.append(defs);
        }
        for (const run of runs(
          s.times,
          s.values,
          x,
          s.gapLimit || options.gapLimit,
          boundary(s.times, tMin), boundary(s.times, tMax, true),
        )) {
          const path = run
            .map(
              (i, j) =>
                (j === 0 ? "M" : "L") +
                x(s.times[i]).toFixed(2) +
                "," +
                y(s.values[i]).toFixed(2),
            )
            .join(" ");
          if (s.area) {
            const base = s.area === "under" ? y(0) : f.bottom;
            const area =
              path +
              " L" +
              x(s.times[run.at(-1)]).toFixed(2) +
              "," +
              base +
              " L" +
              x(s.times[run[0]]).toFixed(2) +
              "," +
              base +
              " Z";
            plot.append(
              svgElement("path", { d: area, fill: "url(#" + gradient.id + ")" }),
            );
          }
          if (run.length === 1)
            plot.append(
              svgElement("circle", {
                cx: x(s.times[run[0]]),
                cy: y(s.values[run[0]]),
                r: 2,
                fill: color,
              }),
            );
          else
            plot.append(
              svgElement("path", {
                d: path,
                fill: "none",
                stroke: color,
                "stroke-width": s.width || 2.25,
                "stroke-linejoin": "round",
                "stroke-linecap": "round",
                "stroke-dasharray": s.dash || "none",
              }),
            );
        }
        const last = boundary(s.times, tMax, true) - 1;
        if (s.times[last] >= tMin && Number.isFinite(s.values[last])) {
          plot.append(svgElement("circle", {class: "line-end", cx: x(s.times[last]),
            cy: y(s.values[last]), r: 3, fill: color, "aria-hidden": "true"}));
        }
      }
    }
    const tip = tooltip(host, f);
    host.querySelector(".chart-tip").setAttribute("role", "status");
    const reading = document.createElement("div");
    reading.className = "timeline-reading";
    reading.id = "timeline-reading-" + ++chartId;
    const tools = document.createElement("div");
    tools.className = "chart-actions";
    const pin = button("Pin observation", () => toggle(group.at ?? lastSeen ?? pick(to, "last")), "Pin");
    const zoomIn = button("Zoom in", () => group.zoom(2), "+");
    const zoomOut = button("Zoom out", () => group.zoom(.5), "−");
    const reset = button("Reset chart view", () => group.reset(), "Reset");
    const windowLabel = document.createElement("span");
    tools.append(pin, zoomIn, zoomOut, reset, windowLabel);
    const footer = document.createElement("div");
    footer.className = "timeline-footer";
    footer.append(reading, tools);
    host.append(footer);
    host.tabIndex = 0;
    host.setAttribute("role", "group");
    host.setAttribute("aria-label", (options.title || "Time series") +
      ". Left and right arrows inspect dates. Enter pins. Plus and minus zoom. Zero resets.");
    host.setAttribute("aria-describedby", reading.id);
    const cursor = svgElement("line", {y1: f.top, y2: f.bottom, class: "crosshair", visibility: "hidden"});
    const brush = svgElement("rect", {y: f.top, height: f.bottom - f.top, fill: "var(--brand)",
      "fill-opacity": .16, "pointer-events": "none", visibility: "hidden"});
    const dots = svgElement("g", {"aria-hidden": "true", "pointer-events": "none"});
    const markers = series.map(s => {
      if (s.detailOnly) return null;
      const dot = svgElement("circle", {class: "inspection-dot", r: 4, fill: s.color || primary,
        visibility: "hidden"});
      dots.append(dot);
      return dot;
    });
    f.svg.append(brush, cursor, dots);
    let lastSeen = null;
    let from, to, drag = null, pending = 0, pointerTime;
    const x = t => f.left + (from === to ? .5 : (t - from) / (to - from)) * (f.right - f.left);
    const clock = px => Math.round(from + (to - from) * (px - f.left) / (f.right - f.left));
    function pick(t, mode) {
      let best = null;
      for (const s of seriesWithData) {
        const times = s.times;
        let i = boundary(times, t, mode === "next" || mode === "last");
        if (mode === "previous" || mode === "last") i--;
        if (mode === "nearest" && i && (i === times.length || t-times[i-1] < times[i]-t)) i--;
        const v = times[i];
        if (v >= from && v <= to && (best === null || Math.abs(v-t) < Math.abs(best-t))) best = v;
      }
      return best;
    }
    function toggle(t) {
      if (t === null) return;
      if (group.pinned && group.at === t) group.clear();
      else group.select(t, host, true);
    }
    function read(at, stamp, active, pinned, zoomed) {
      const visible = at !== null && at >= from && at <= to;
      if (!visible) {
        for (const dot of dots.children) dot.setAttribute("visibility", "hidden");
      }
      cursor.setAttribute("visibility", visible ? "visible" : "hidden");
      pin.setAttribute("aria-pressed", String(pinned));
      pin.textContent = pinned ? "Unpin" : "Pin";
      pin.setAttribute("aria-label", pinned ? "Unpin observation" : "Pin observation");
      pin.title = pin.getAttribute("aria-label");
      reset.disabled = !zoomed && !pinned && at === null;
      zoomOut.disabled = !zoomed;
      zoomIn.disabled = to - from <= 1;
      if (!visible) {
        options.onInspect?.(null);
        if (lastSeen < from || lastSeen > to) lastSeen = null;
        reading.removeAttribute("data-inspecting");
        reading.textContent = "Tap to pin · Drag to zoom · Arrows to inspect";
        tip.hide();
        return;
      }
      lastSeen = at;
      const px = x(at);
      cursor.setAttribute("x1", px);
      cursor.setAttribute("x2", px);
      const rows = series.map((s, n) => {
        const i = boundary(s.times, at);
        const y = project[s.axis || "left"];
        if (markers[n]) {
          const measured = s.times[i] === at && Number.isFinite(s.values[i]) && y;
          markers[n].setAttribute("visibility", measured ? "visible" : "hidden");
          if (measured) {
            markers[n].setAttribute("cx", px);
            markers[n].setAttribute("cy", y(s.values[i]));
          }
        }
        const value = s.times[i] !== at ? "No observation" : Number.isFinite(s.values[i])
          ? (s.detailFormat || options.detailFormat || format)(s.values[i]) : "Missing";
        if (n === 0) options.onInspect?.({stamp, value, pinned});
        return s.label + "  " + value;
      });
      reading.setAttribute("data-inspecting", "");
      const date = document.createElement("strong");
      date.textContent = (pinned ? "Pinned · " : "") + stamp;
      reading.replaceChildren(date);
      for (const row of rows) {
        const entry = document.createElement("span");
        entry.textContent = row;
        reading.append(" ", entry);
      }
      if (active) tip.show(px, stamp, rows);
      else tip.hide();
    }
    function position(e) {
      const matrix = f.svg.getScreenCTM();
      if (!matrix) return null;
      const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
      return {x: Math.max(f.left, Math.min(f.right, p.x)),
        inside: p.x >= f.left - 1 && p.x <= f.right + 1 && p.y >= f.top && p.y <= f.bottom};
    }
    function inspectAt(px) {
      const t = clock(px), closest = pick(t, "nearest");
      return closest !== null && Math.abs(x(closest) - px) <= 12 ? closest : t;
    }
    function cancelHover() { cancelAnimationFrame(pending); pending = 0; }
    f.svg.style.touchAction = "pan-y";
    f.svg.onpointermove = e => {
      const p = position(e);
      if (!p || e.isPrimary === false) return;
      if (drag) {
        if (drag.id !== e.pointerId) return;
        brush.setAttribute("x", Math.min(drag.x, p.x));
        brush.setAttribute("width", Math.abs(drag.x - p.x));
        brush.setAttribute("visibility", "visible");
      } else if (!group.pinned && p.inside) {
        pointerTime = inspectAt(p.x);
        if (!pending) pending = requestAnimationFrame(() => {
          pending = 0;
          if (!group.pinned) group.select(pointerTime, host);
        });
      } else if (!p.inside) { cancelHover(); group.leave(host); }
    };
    f.svg.onpointerdown = e => {
      const p = position(e);
      if (e.button !== 0 || e.isPrimary === false || !p?.inside) return;
      cancelHover();
      host.focus({preventScroll: true});
      drag = {id: e.pointerId, x: p.x, clientX: e.clientX};
      f.svg.setPointerCapture(e.pointerId);
    };
    f.svg.onpointerup = e => {
      if (!drag || e.pointerId !== drag.id) return;
      const start = drag, p = position(e);
      drag = null;
      brush.setAttribute("visibility", "hidden");
      if (!p) return;
      if (Math.abs(e.clientX - start.clientX) < 5) toggle(inspectAt(p.x));
      else group.range(clock(Math.min(start.x, p.x)), clock(Math.max(start.x, p.x)));
    };
    f.svg.onlostpointercapture = f.svg.onpointercancel = () => {
      drag = null;
      brush.setAttribute("visibility", "hidden");
    };
    host.onpointerleave = () => { cancelHover(); if (!drag) group.leave(host); };
    host.onfocusout = e => { if (!host.contains(e.relatedTarget)) group.leave(host); };
    host.onkeydown = e => {
      if (e.target !== host || e.altKey || e.metaKey || e.ctrlKey) return;
      const t = group.at;
      let time;
      switch (e.key) {
        case "Home": time = pick(from, "first"); break;
        case "End": time = pick(to, "last"); break;
        case "ArrowLeft": time = t === null ? pick(to, "last") : pick(t, "previous"); break;
        case "ArrowRight": time = t === null ? pick(from, "first") : pick(t, "next"); break;
        case "Enter": case " ": toggle(t ?? pick(to, "last")); break;
        case "+": case "=": group.zoom(2); break;
        case "-": group.zoom(.5); break;
        case "0": group.reset(); break;
        case "Escape": group.clear(); break;
        default: return;
      }
      cancelHover();
      if (time != null) group.select(time, host, group.pinned);
      e.preventDefault();
    };
    group.mount(host, {draw(a, b) {
      from = a;
      to = b;
      windowLabel.textContent = group.zoomed ? "Showing " + timeStamp(a) + " – " + timeStamp(b) : "";
      draw(a, b);
    }, read});
  }

  // Session labels identify the trading day. Only a supplied clock identifies a close instant.
  function activity(host, rows, labels) {
    if (!host || !rows.length) return;
    const title = "Strategy counts and intraday and overnight margin in US dollars";
    const f = frame(host, title, 352, 56);
    const plot = svgElement("g", {});
    f.svg.append(plot);
    const dollars = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD",
      notation: "compact", maximumFractionDigits: 1});
    const amount = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
    const dayStart = iso => Date.parse(iso + "T00:00:00Z");
    function clock(value) {
      if (typeof value === "string" && /T.*(?:Z|[+-]\d\d:\d\d)$/i.test(value)) value = Date.parse(value);
      return Number.isSafeInteger(value) ? value : null;
    }

    const segments = [], sessions = [], margins = [], keyboard = [];
    const tracks = new Map();
    function append(track, basis, at, value, continuous) {
      const key = track + ":" + basis;
      let line = tracks.get(key);
      if (!continuous || !line) {
        line = {track, basis, times: [], values: []};
        tracks.set(key, line);
        segments.push(line);
      }
      line.times.push(at);
      line.values.push(value);
    }
    let first = dayStart(labels.range?.from || rows[0].date);
    let last = dayStart(labels.range?.to || rows.at(-1).date) + DAY - 1;
    for (let i = 0; i < rows.length; i++) {
      const row = rows[i], day = dayStart(row.date), close = clock(row.closeTime);
      const session = {row, i, kind: "session", at: close ?? day + DAY - 1, time: close,
        first: day, last: day + DAY - 1, closes: new Map()};
      const prior = sessions.at(-1);
      const adjacent = prior && day === dayStart(prior.row.date) + DAY && prior.at < session.at;
      for (const [key, track] of [["active", "active"], ["overnight", "held"]]) {
        if (!Number.isFinite(row[key])) continue;
        append(track, "", session.at, row[key], adjacent && Number.isFinite(prior.row[key]));
      }
      if (Number.isFinite(row.marginUsd)) session.closes.set(row.marginBasis, row.marginUsd);
      if (Number.isFinite(row.overnightScenarioUsd)) session.closes.set("schedule_scenario", row.overnightScenarioUsd);
      for (const [basis, value] of session.closes) {
        append("margin", basis, session.at, value, adjacent && prior.closes.has(basis));
        const point = {row, i, kind: "overnight", at: session.at, time: close, value, basis};
        session.close ??= point;
        margins.push(point);
        keyboard.push(point);
      }
      if (!session.close) keyboard.push(session);
      let previous = null;
      for (const source of row.intradayMargin || []) {
        const time = clock(source.time);
        if (time !== null) {
          session.first = Math.min(session.first, time);
          session.last = Math.max(session.last, time);
        }
        if (time === null || !Number.isFinite(source.marginUsd)) {
          previous = null;
          continue;
        }
        const point = {row, i, kind: "intraday", at: time, time, value: source.marginUsd,
          basis: source.marginBasis, source};
        append("intraday", point.basis, time, point.value,
          previous !== null && previous.at < time && previous.basis === point.basis);
        previous = point;
        margins.push(point);
        keyboard.push(point);
      }
      session.first = Math.min(session.first, session.at);
      session.last = Math.max(session.last, session.at);
      first = Math.min(first, session.first);
      last = Math.max(last, session.last);
      sessions.push(session);
    }
    const byTime = (a, b) => a.at - b.at;
    margins.sort(byTime);
    keyboard.sort(byTime);
    const countsByTime = [...sessions].sort(byTime);
    function draw(from, to) {
      plot.replaceChildren();
      const x = t => f.left + (t - from) / (to - from) * (f.right - f.left);
      const inView = p => p.at >= from && p.at <= to;
      const countRows = countsByTime.filter(inView), amounts = margins.filter(inView);
      const countScale = {lo: 0, hi: 1, ticks: [0, 1]};
      let maxCount = 0, maxAmount = 0;
      const hasCounts = countRows.some(p => Number.isFinite(p.row.active) || Number.isFinite(p.row.overnight));
      for (const p of countRows) maxCount = Math.max(maxCount, p.row.active || 0, p.row.overnight || 0);
      for (const p of amounts) maxAmount = Math.max(maxAmount, p.value);
      const step = Math.max(1, Math.ceil(maxCount / 4));
      countScale.hi = Math.max(1, Math.ceil(maxCount / step)) * step;
      countScale.ticks = Array.from({length: countScale.hi / step + 1}, (_, i) => i * step);
      const marginScale = amounts.length && bounds(0, maxAmount || 1, true);
      const countLabels = hasCounts ? countScale.ticks.map(String) : [];
      const marginLabels = marginScale ? tickLabels(marginScale, dollars.format) : [];
      f.left = axisLeft(f, [...countLabels, ...marginLabels], 56);
      function axis(top, bottom, heading, scale, labels, emptyText) {
        plot.append(svgElement("text", {x: f.left, y: top - 12, class: "track-title"}, heading));
        if (scale) return grid({...f, svg: plot, top, bottom}, scale, labels);
        plot.append(svgElement("text", {x: (f.left + f.right) / 2, y: (top + bottom) / 2,
          "text-anchor": "middle"}, emptyText));
        return null;
      }
      const cy = axis(30, 132, "Strategies", hasCounts && countScale, countLabels, "No strategy counts recorded");
      const my = axis(183, 317, "Intraday and overnight margin · USD",
        marginScale, marginLabels, "No margin recorded");
      const paths = new Map();
      for (const {track, basis, times, values} of segments) {
        if (times.at(-1) < from || times[0] > to) continue;
        const counts = track === "active" || track === "held";
        const y = counts ? cy : my;
        if (!y) continue;
        const key = track + ":" + basis;
        if (!paths.has(key)) paths.set(key, {track, basis, strokes: []});
        const strokes = paths.get(key).strokes;
        // Decimate only the displayed geometry. Inspection and peaks use every source observation.
        const a = times[0] >= from ? 0 : times.findIndex(t => t >= from);
        const b = times.at(-1) <= to ? times.length : times.findIndex(t => t > to);
        const visibleTimes = times.slice(a, b), visibleValues = values.slice(a, b);
        for (const run of runs(visibleTimes, visibleValues, x)) {
          let d = "";
          for (const i of run) {
            const px = x(visibleTimes[i]).toFixed(2), py = y(visibleValues[i]).toFixed(2);
            d += !d ? "M" + px + "," + py : counts ? "H" + px + "V" + py : "L" + px + "," + py;
          }
          strokes.push(run.length === 1 ? d + "h0.01" : d);
        }
      }
      for (const {track, basis, strokes} of paths.values()) {
        if (!strokes.length) continue;
        const intraday = track === "intraday";
        const color = track === "active" ? "var(--activity)" : track === "held" ? "var(--overnight)"
          : intraday ? (labels.intradayColor?.(basis) || "var(--brand)") : labels.color(basis);
        const dash = track === "active" ? "" : track === "held" ? "5 3"
          : intraday ? (labels.intradayDash?.(basis) ?? labels.dash(basis)) : labels.dash(basis);
        plot.append(svgElement("path", {d: strokes.join(" "), fill: "none", stroke: color,
          "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round",
          "stroke-dasharray": dash || "none", "data-track": track, "data-basis": basis}));
      }
      timeTicks({...f, svg: plot}, from, to, x);
      return {x, cy, my, countRows, amounts, points: keyboard.filter(inView)};
    }

    function describe(point) {
      const lines = labels.describe?.(point.row, point.kind === "session" ? undefined : payload(point)) || [];
      if (point.kind === "intraday") {
        const name = labels.intradayLabel?.(point.basis) || "Intraday " + String(point.basis || "margin").replaceAll("_", " ");
        return [name + "  " + amount.format(point.value), ...lines];
      }
      if (point.kind === "overnight" && point.basis === "schedule_scenario" && point.row.marginBasis !== point.basis) {
        return ["Overnight margin scenario  " + amount.format(point.value), ...lines];
      }
      return lines;
    }
    function payload(p) {
      return p.kind === "session" ? undefined
        : {...p.source, kind: p.kind, time: p.time, marginUsd: p.value, marginBasis: p.basis};
    }
    return activityInteractions(host, f, {first, last, sessions, margins, title, draw, describe},
      (p) => labels.select?.(p.row, payload(p)), labels.onZoom);
  }

  function activityInteractions(host, f, data, select, onZoom) {
    const {first, last, sessions} = data;
    let from = first, to = last, view = data.draw(from, to);
    const tip = tooltip(host, f);
    const reading = host.querySelector(".chart-tip");
    reading.setAttribute("role", "status");
    reading.setAttribute("aria-atomic", "true");
    const crosshair = svgElement("line", {y1: 30, y2: 317, class: "crosshair", visibility: "hidden"});
    const brush = svgElement("rect", {y: 30, height: 287, fill: "var(--brand)", "fill-opacity": .14,
      stroke: "var(--brand)", "stroke-width": 1, "pointer-events": "none", visibility: "hidden"});
    f.svg.append(brush, crosshair);
    let current = null, drag = null, anchor = null;
    const limit = (n, a, b) => Math.max(a, Math.min(n, b));
    const timeAt = px => from + (px - f.left) / (f.right - f.left) * (to - from);
    function hide() {
      tip.hide();
      crosshair.setAttribute("visibility", "hidden");
    }
    function clearBrush() {
      anchor = null;
      brush.setAttribute("visibility", "hidden");
    }
    function brushTo(a, b) {
      brush.setAttribute("x", Math.min(a, b));
      brush.setAttribute("width", Math.abs(a - b));
      brush.setAttribute("visibility", "visible");
    }
    function viewport(a, b) {
      if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) return;
      const span = limit(Math.round(b - a), 1, last - first);
      a = limit(Math.round(a), first, last - span);
      if (a === from && a + span === to) return;
      from = a;
      to = a + span;
      clearBrush();
      hide();
      view = data.draw(from, to);
      onZoom?.({from, to});
    }
    function zoomBy(factor, at = current && current.at >= from && current.at <= to ? current.at : (from + to) / 2) {
      if (Number.isFinite(factor) && factor > 0) viewport(at + (from - at) / factor, at + (to - at) / factor);
    }
    function resetZoom() { clearBrush(); viewport(first, last); }
    function zoomToSession(date) {
      const s = sessions.find(p => p.row.date === date);
      if (s) viewport(s.first, s.last);
    }
    function show(p) {
      if (!p) return hide();
      if (current === p && crosshair.getAttribute("visibility") === "visible") return;
      current = p;
      const x = view.x(p.at);
      crosshair.setAttribute("x1", x);
      crosshair.setAttribute("x2", x);
      crosshair.setAttribute("visibility", "visible");
      const heading = p.row.date + " session" + (p.time === null ? "" : " · " +
        new Date(p.time).toISOString().replace("T", " ").replace(/(?:\.000)?Z$/, " UTC"));
      tip.show(x, heading, data.describe(p));
    }
    function showAt(i) {
      const s = sessions[i];
      if (!s) return hide();
      if (s.at < from || s.at > to) {
        const half = (to - from) / 2;
        viewport(s.at - half, s.at + half);
      }
      show(s.close || s);
    }
    function zoomRegion(a, b) {
      const lo = Math.min(a, b), hi = Math.max(a, b);
      let peak = null;
      for (const p of view.amounts) {
        if (p.at > hi) break;
        if (p.at >= lo && (!peak || p.value > peak.value)) peak = p;
      }
      clearBrush();
      viewport(lo, hi);
      if (peak) { show(peak); select(peak); }
    }
    function position(e) {
      const ctm = f.svg.getScreenCTM();
      if (!ctm) return null;
      return new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
    }
    // Hit the centre of a boundary marker even when the browser rounds a scaled device pixel.
    const inside = p => p && p.x >= f.left - 2 && p.x <= f.right + 2 && p.y >= 28 && p.y <= 319;
    function hit(p) {
      if (!inside(p)) return null;
      const counts = p.y <= 142;
      if ((counts && !view.cy) || (!counts && p.y < 173)) return null;
      const points = counts ? view.countRows : view.amounts;
      const earliest = timeAt(p.x - 10);
      let lo = 0, hi = points.length;
      while (lo < hi) {
        const mid = (lo + hi) >>> 1;
        if (points[mid].at < earliest) lo = mid + 1;
        else hi = mid;
      }
      let best = null, distance = Infinity;
      for (let i = lo; i < points.length; i++) {
        const q = points[i], dx = view.x(q.at) - p.x;
        if (dx > 10) break;
        const ys = counts ? [q.row.active, q.row.overnight].filter(Number.isFinite).map(view.cy)
          : [view.my(q.value)];
        for (const y of ys) {
          const d = dx * dx + (y - p.y) ** 2;
          if (d < distance) { best = q; distance = d; }
        }
      }
      return best;
    }

    host.tabIndex = 0;
    host.style.touchAction = "pan-y";
    host.setAttribute("role", "group");
    host.setAttribute("aria-label", data.title +
      ". Arrows inspect observations. Enter selects. Shift and arrows mark a region. Enter zooms to its peak. Plus and minus zoom. Zero resets.");
    host.onwheel = e => {
      const p = position(e);
      if (!inside(p) || !e.deltaY || !e.cancelable) return;
      e.preventDefault();
      const pixels = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? f.height : 1);
      zoomBy(Math.exp(limit(-pixels / 420, -1, 1)), timeAt(limit(p.x, f.left, f.right)));
    };
    host.onpointerdown = e => {
      const p = position(e);
      if (e.button !== 0 || e.isPrimary === false || !inside(p)) return;
      clearBrush();
      host.focus({preventScroll: true});
      drag = {id: e.pointerId, x: limit(p.x, f.left, f.right), clientX: e.clientX};
      host.setPointerCapture(e.pointerId);
    };
    host.onpointermove = e => {
      const p = position(e);
      if (!p) return;
      if (drag) {
        if (e.pointerId !== drag.id || Math.abs(e.clientX - drag.clientX) < 4) return;
        hide();
        brushTo(drag.x, limit(p.x, f.left, f.right));
      } else show(hit(p));
    };
    host.onpointerup = e => {
      if (!drag || drag.id !== e.pointerId) return;
      const start = drag, p = position(e);
      drag = null;
      if (host.hasPointerCapture(e.pointerId)) host.releasePointerCapture(e.pointerId);
      clearBrush();
      if (!p) return;
      if (Math.abs(e.clientX - start.clientX) >= 4) {
        zoomRegion(timeAt(start.x), timeAt(limit(p.x, f.left, f.right)));
      } else {
        const q = hit(p);
        if (q) { show(q); select(q); }
      }
    };
    host.onpointercancel = host.onlostpointercapture = () => { drag = null; clearBrush(); };
    host.onpointerleave = () => { if (!drag) hide(); };
    host.onblur = () => { clearBrush(); hide(); };
    host.onkeydown = e => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const points = view.points;
      if (!["ArrowLeft", "ArrowRight", "Home", "End", "Escape", "Enter", "+", "=", "-", "0"].includes(e.key)) return;
      e.preventDefault();
      if (e.key === "0") return resetZoom();
      if (e.key === "Escape") { clearBrush(); hide(); return; }
      if (["+", "=", "-"].includes(e.key)) return zoomBy(e.key === "-" ? .5 : 2);
      if (!points.length) return;
      if (e.key === "Enter") {
        if (anchor !== null && current && anchor !== current.at) zoomRegion(anchor, current.at);
        else if (current && current.at >= from && current.at <= to) select(current);
        return;
      }
      let i = points.indexOf(current);
      if (i < 0 && current?.kind === "session") i = points.indexOf(sessions[current.i].close);
      if (i < 0) i = points.length - 1;
      if (e.shiftKey && anchor === null) anchor = points[i].at;
      if (!e.shiftKey) clearBrush();
      i = e.key === "Home" ? 0 : e.key === "End" ? points.length - 1
        : limit(i + (e.key === "ArrowLeft" ? -1 : 1), 0, points.length - 1);
      show(points[i]);
      if (anchor !== null) brushTo(view.x(anchor), view.x(current.at));
    };
    function inspectMargin(i, kind, time, basis) {
      const p = data.margins.find(p => p.i === i && p.kind === kind && p.time === time && p.basis === basis);
      if (p) { zoomToSession(p.row.date); show(p); select(p); }
    }
    return {showAt, inspectMargin, hide, resetZoom, zoomToSession, zoomBy};
  }

  // Build tables on demand. The pager retains only the starting offsets of visited pages.
  const barSelections = new WeakMap();
  function barInspector(host, data, options, format) {
    const choices = document.createElement("details");
    choices.className = "bar-table";
    const summary = document.createElement("summary");
    summary.textContent = options.countScale ? "Explore bins" : "Explore bars";
    choices.append(summary);
    const detail = document.createElement("section");
    detail.className = "bar-inspection";
    detail.hidden = true;
    host.append(choices, detail);
    function table(headers, description) {
      const wrap = document.createElement("div");
      wrap.className = "table-wrap";
      const table = document.createElement("table");
      wrap.tabIndex = 0;
      table.createCaption().textContent = description;
      const headings = table.createTHead().insertRow();
      for (const label of headers) {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = label;
        headings.append(th);
      }
      wrap.append(table);
      return [wrap, table.createTBody()];
    }
    function inspect(i, focus = true) {
      const item = data[i];
      const previous = host.querySelector('[aria-selected="true"]');
      if (previous) {
        previous.removeAttribute("data-selected");
        previous.setAttribute("aria-selected", "false");
      }
      barSelections.set(host, {data, i});
      const bar = host.querySelector('[data-bar-index="' + i + '"]');
      bar.setAttribute("data-selected", "");
      bar.setAttribute("aria-selected", "true");
      const heading = document.createElement("strong");
      heading.tabIndex = -1;
      heading.textContent = item.label + " · " + (item.detail || format(item.value));
      const close = button("Close bar details", () => {
        detail.hidden = true;
        bar.removeAttribute("data-selected");
        bar.setAttribute("aria-selected", "false");
        barSelections.delete(host);
        bar.focus();
      }, "Close");
      detail.replaceChildren(heading, close);
      detail.hidden = false;
      const source = options.observations;
      if (source) {
        const pages = document.createElement("div");
        detail.append(pages);
        const starts = [0];
        function page(moveFocus) {
          pages.replaceChildren();
          let count = 0, cursor = starts.at(-1);
          const [wrap, body] = table(source.show ? [...source.headers, "Inspect"] : source.headers,
            source.caption || "Recorded observations in the selected bar.");
          for (; cursor < source.length; cursor++) {
            if (!source.matches(item, cursor)) continue;
            if (count === 10) break;
            const row = body.insertRow();
            for (const value of source.cells(cursor)) row.insertCell().textContent = value;
            if (source.show) {
              const index = cursor;
              row.insertCell().append(button("Show on timeline", () => source.show(index)));
            }
            count++;
          }
          if (count) pages.append(wrap);
          else pages.textContent = "No recorded observations in this group.";
          if (starts.length > 1 || cursor < source.length) {
            const previous = button("Previous observations", () => { starts.pop(); page(-1); }, "Previous");
            previous.disabled = starts.length === 1;
            const next = button("Next observations", () => { starts.push(cursor); page(1); }, "Next");
            next.disabled = cursor === source.length;
            const label = document.createElement("span");
            const first = 1 + (starts.length - 1) * 10;
            label.textContent = first + "–" + (first + count - 1);
            const nav = document.createElement("div");
            nav.className = "chart-actions";
            nav.append(previous, label, next);
            pages.append(nav);
            if (moveFocus) (moveFocus > 0 && !next.disabled || previous.disabled ? next : previous).focus();
          }
        }
        page(0);
      }
      if (focus) heading.focus();
    }
    choices.ontoggle = () => {
      if (!choices.open || choices.children.length > 1) return;
      const [wrap, body] = table(options.tableHeaders || [options.countScale ? "Range" : "Bar", options.countScale ? "Observations" : "Value"],
        options.tableCaption || (options.countScale
          ? "Each row counts observations in one range. Select a range to inspect its records."
          : "Select a row to inspect its plotted value."));
      data.forEach((item, i) => {
        if (!Number.isFinite(item.value)) return;
        const row = body.insertRow();
        row.insertCell().append(button(item.label, () => inspect(i)));
        row.insertCell().textContent = options.countScale ? format(item.value) : item.detail || format(item.value);
      });
      choices.append(wrap);
    };
    return {inspect, restore() {
      const saved = barSelections.get(host);
      if (saved?.data === data) inspect(saved.i, false);
      else barSelections.delete(host);
    }};
  }

  function bars(host, data, options = {}) {
    if (!host) return;
    const usable = data.filter((d) => Number.isFinite(d.value));
    if (!usable.length) {
      empty(host, options.empty || "This period has no recorded observations.");
      return;
    }
    const format = options.format || ((n) => axisFormat.format(n));
    const values = usable.map((d) => d.value);
    const maximum = Math.max(...values);
    const isCount = Boolean(options.countScale);
    const positive = isCount ? values.filter((n) => n > 0).sort((a, b) => a - b) : [];
    const middle = positive[Math.floor((positive.length - 1) / 2)] || 1;
    const concentrated = maximum >= 20 && (maximum >= 8 * middle ||
      (values.length > 1 && maximum >= 0.65 * values.reduce((a, b) => a + b, 0)));
    const choice = host.dataset.countPreference || options.countScale;
    const logarithmic = isCount && (choice === "log" || (choice === "auto" && concentrated));
    let scale = bounds(Math.min(...values), maximum, true);
    if (logarithmic) {
      const hi = Math.max(1, maximum);
      const ticks = [0, 1];
      for (let power = 10; power <= hi; power *= 10) ticks.push(power);
      if (hi >= 2 * ticks.at(-1)) ticks.push(hi);
      scale = { lo: 0, hi, ticks, project: Math.log1p };
    } else if (isCount) {
      scale.ticks = scale.ticks.filter(Number.isInteger);
    }
    const labels = tickLabels(scale, format);
    const axisTitle = isCount ? options.tableHeaders?.[1] || "Observations" : "";
    const f = frame(
      host,
      (options.title || "Bar chart") + (isCount ? (logarithmic ? " · logarithmic count axis" : " · linear count axis") : ""),
      (options.height || 205) + (axisTitle ? 20 : 0),
      27,
    );
    f.svg.setAttribute("role", "listbox");
    f.svg.setAttribute("aria-description", "Use the arrows to inspect bars. Enter or Space opens details.");
    if (axisTitle) {
      f.top += 20;
      f.svg.append(svgElement("text", {class: "bar-axis-title", x: 1, y: 13}, axisTitle));
    }
    f.left = axisLeft(f, labels, 27);
    const y = grid(f, scale, labels),
      width = (f.right - f.left) / data.length,
      gap = Math.min(isCount ? 3 : 10, width * (isCount ? 0.13 : 0.24));
    const stride = Math.max(
      1,
      Math.ceil(
        data.length /
          Math.max(
            2,
            Math.floor((f.right - f.left) / (options.labelWidth || 37)),
          ),
      ),
    );
    const tip = tooltip(host, f);
    const inspector = barInspector(host, data, options, format);
    const firstBar = data.indexOf(usable[0]);
    const lastBar = data.lastIndexOf(usable.at(-1));
    const labelsPlaced = [];
    data.forEach((item, i) => {
      if (!Number.isFinite(item.value)) return;
      const x = f.left + i * width,
        v = item.value,
        pos = y(v);
      const box = svgElement("rect", {
        x: x + gap / 2,
        y: Math.min(y(0), pos),
        width: Math.max(0.3, width - gap),
        height: Math.abs(pos - y(0)),
        rx: Math.min(2, width * 0.1, Math.abs(pos - y(0)) / 2),
        role: "option",
        "aria-selected": "false",
        fill: item.color || (v < 0 ? "var(--loss)" : primary),
        tabindex: i === firstBar ? "0" : "-1",
        "data-bar-index": i,
      });
      const help = isCount ? item.label + " · " + (item.detail || format(v))
        : item.detail || item.label + " · " + format(v);
      box.append(svgElement("title", {}, help));
      box.setAttribute("aria-label", help);
      const column = svgElement("g", {class: "bar-column"});
      const hit = svgElement("rect", {class: "bar-target", x, y: f.top, width,
        height: f.bottom - f.top, fill: "transparent", "aria-hidden": "true"});
      const show = () => tip.show(x + width / 2, item.label, [item.detail || format(v)]);
      column.onpointerenter = show;
      box.onfocus = () => {
        f.svg.querySelector('[role="option"][tabindex="0"]')?.setAttribute("tabindex", "-1");
        box.setAttribute("tabindex", "0");
        show();
      };
      column.onpointerleave = box.onblur = tip.hide;
      box.onclick = () => inspector.inspect(i);
      box.onkeydown = e => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inspector.inspect(i); }
        else if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) {
          e.preventDefault();
          const step = e.key === "ArrowLeft" || e.key === "End" ? -1 : 1;
          let j = e.key === "Home" ? 0 : e.key === "End" ? data.length - 1 : i + step;
          while (j >= 0 && j < data.length && !Number.isFinite(data[j].value)) j += step;
          f.svg.querySelector('[data-bar-index="' + j + '"]')?.focus();
        }
      };
      hit.onclick = box.onclick;
      column.append(hit, box);
      if (v !== 0) {
        const inset = Math.min(width / 4, gap / 2 + 1);
        column.append(svgElement("line", {class: "bar-cap", x1: x + inset, x2: x + width - inset,
          y1: pos, y2: pos, stroke: box.getAttribute("fill"), "pointer-events": "none"}));
      }
      f.svg.append(column);
      if (i % stride !== 0 && i !== lastBar) return;
      const label = svgElement("text", {class: "bar-label", y: f.height - 6}, item.short || item.label);
      f.svg.append(label);
      const size = label.getComputedTextLength();
      const left = Math.max(1, Math.min(f.width - size - 1, x + width / 2 - size / 2));
      if (size > f.width - 2) { label.remove(); return; }
      if (i === lastBar && labelsPlaced.length > 1 && left < labelsPlaced.at(-1).edge + 7) {
        const previous = labelsPlaced.pop();
        previous.label.remove();
        previous.notch.remove();
      }
      if (labelsPlaced.length && left < labelsPlaced.at(-1).edge + 7) { label.remove(); return; }
      label.setAttribute("x", left);
      const center = x + width / 2;
      const notch = svgElement("line", {class: "time-notch", x1: center, x2: center,
        y1: f.bottom + 2, y2: f.bottom + 6});
      f.svg.append(notch);
      labelsPlaced.push({label, notch, edge: left + size});
    });
    if (isCount && options.tableHeaders?.[0]) {
      const caption = document.createElement("div");
      caption.className = "bar-domain";
      caption.textContent = options.tableHeaders[0];
      f.svg.after(caption);
    }
    inspector.restore();
    if (isCount) {
      host.dataset.countScale = logarithmic ? "log" : "linear";
      const control = document.createElement("button");
      control.type = "button";
      control.className = "count-scale";
      control.textContent = logarithmic ? "Log count axis" : "Linear count axis";
      control.setAttribute("aria-pressed", String(logarithmic));
      control.setAttribute("aria-label", "Log count axis");
      control.title = logarithmic
        ? "Bar height uses log(1 + count). Counts and empty bins keep their original values. Switch to linear."
        : "Bar height is proportional to the observation count. Switch to logarithmic.";
      control.onclick = () => {
        host.dataset.countPreference = logarithmic ? "linear" : "log";
        bars(host, data, options);
        host.querySelector(".count-scale").focus();
      };
      host.insertBefore(control, host.querySelector(".bar-table"));
    }
  }
  window.PerformanceCharts = { line, bars, activity, empty, timelineGroup };
})();
