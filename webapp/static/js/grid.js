(function () {
  var DAY = 864e5;
  function dayNum(d) {
    return Math.floor(
      Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY,
    );
  }
  function toDate(n) {
    return new Date(n * DAY);
  }
  var root = document.body;
  var API = root.dataset.api;

  function isoToDay(s) {
    var p = s.split("-");
    return Math.floor(Date.UTC(p[0], p[1] - 1, p[2]) / DAY);
  }
  function dayToIso(n) {
    return toDate(n).toISOString().slice(0, 10);
  }

    var TODAY = isoToDay(root.dataset.today);
  if (isNaN(TODAY)) {
    console.warn("data-today missing or invalid:", root.dataset.today);
    var n = new Date();
    TODAY = Math.floor(Date.UTC(n.getFullYear(), n.getMonth(), n.getDate()) / DAY);
  }
    reqId = 0;

  function groupFloors(rooms) {
    var map = {},
      out = [];
    rooms.forEach(function (r) {
      if (!map[r.floor]) {
        map[r.floor] = { name: "Floor " + r.floor, rooms: [] };
        out.push(map[r.floor]);
      }
      map[r.floor].rooms.push([r.number, r.type]);
    });
    return out;
  }
  var offset = 0;

  function mondayOf(n) {
    var dow = (toDate(n).getUTCDay() + 6) % 7;
    return n - dow;
  }
  var fmtDay = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    timeZone: "UTC",
  });
  var fmtShort = new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  var fmtFull = new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }
  function esc(s) {
    return String(s).replace(/[&<>]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c];
    });
  }

  async function render() {
    var ws = mondayOf(TODAY) + offset * 7,
      we = ws + 7;
    var id = ++reqId,
      data;

    try {
      var res = await fetch(API + "?start=" + dayToIso(ws), {
        credentials: "same-origin",
      });
      if (!res.ok) throw new Error(res.status);
      data = await res.json();
    } catch (e) {
        console.error("Grid load failed:", e);
      document.getElementById("tbl").innerHTML =
        // "<p style='padding:16px'>Couldn’t load bookings. Check your connection and try another week.</p>";
        "<p style='padding:16px'>Couldn’t load bookings: " + e.message + "</p>";
        
      return;
    }
    if (id !== reqId) return; // a newer click already replaced this request

    var floors = groupFloors(data.rooms),
      byRoom = {};
    data.stays.forEach(function (s) {
      s.start = isoToDay(s.start);
      s.end = isoToDay(s.end);
      (byRoom[s.room] = byRoom[s.room] || []).push(s);
    });

    var tbl = document.getElementById("tbl");
    tbl.innerHTML = "";
    tbl.style.setProperty("--tc", "132px repeat(7,minmax(96px,1fr))");

    document.getElementById("range").textContent =
      fmtShort.format(toDate(ws)) + " – " + fmtFull.format(toDate(we - 1));
    document.getElementById("badge").classList.toggle("on", offset === 0);

    var hd = el("div", "row hd");
    hd.appendChild(el("div", "rm", "Room"));
    for (var i = 0; i < 7; i++) {
      var n = ws + i;
      var c = el(
        "div",
        "c" + (n === TODAY ? " today" : ""),
        "<span>" +
          fmtDay.format(toDate(n)) +
          "</span><b>" +
          toDate(n).getUTCDate() +
          "</b>",
      );
      c.style.gridColumn = i + 2;
      hd.appendChild(c);
    }
    tbl.appendChild(hd);

    var occ = [0, 0, 0, 0, 0, 0, 0],
      total = 0;
    floors.forEach(function (f) {
      tbl.appendChild(el("div", "floor", esc(f.name)));
      f.rooms.forEach(function (rm) {
        total++;
        var row = el("div", "row room");
        var lab = el(
          "div",
          "rm",
          "<b>" + rm[0] + "</b><small>" + rm[1] + "</small>",
        );
        row.appendChild(lab);
        for (var i = 0; i < 7; i++) {
          var n = ws + i,
            dow = (toDate(n).getUTCDay() + 6) % 7;
          var c = el(
            "div",
            "cell" + (dow >= 5 ? " we" : "") + (n === TODAY ? " today" : ""),
          );
          c.style.gridColumn = i + 2;
          row.appendChild(c);
        }
        (byRoom[rm[0]] || []).forEach(function (s) {
          if (s.end <= ws || s.start >= we) return;
          var a = Math.max(s.start, ws) - ws,
            b = Math.min(s.end, we) - ws;
          if (!s.maint) for (var d = a; d < b; d++) occ[d]++;
          var st = s.maint
            ? "maint"
            : s.end <= TODAY
              ? "depart"
              : s.start <= TODAY
                ? "inhouse"
                : "arrive";
          var cl = (s.start < ws ? " cl" : "") + (s.end > we ? " cr" : "");
          var bar = el(
            "div",
            "stay " + st + cl,
            "<span>" +
              (s.start < ws ? "‹ " : "") +
              esc(s.guest) +
              (s.end > we ? " ›" : "") +
              "</span>",
          );
          bar.style.gridColumn = a + 2 + " / " + (b + 2);
          var nights = s.end - s.start;
          bar._tip = s.maint
            ? "Out of service · " +
              fmtShort.format(toDate(s.start)) +
              " to " +
              fmtShort.format(toDate(s.end))
            : "<b>" +
              esc(s.guest) +
              "</b><br>Room " +
              rm[0] +
              " · " +
              nights +
              (nights === 1 ? " night" : " nights") +
              "<br>In " +
              fmtShort.format(toDate(s.start)) +
              " · out " +
              fmtShort.format(toDate(s.end));
          row.appendChild(bar);
        });
        tbl.appendChild(row);
      });
    });

    var foot = el("div", "row foot");
    foot.appendChild(el("div", "rm", "Occupied"));
    for (var j = 0; j < 7; j++) {
      var cc = el(
        "div",
        "cell" + (ws + j === TODAY ? " today" : ""),
        occ[j] + "<span class='small'>/ " + total + "</span>",
      );
      cc.style.gridColumn = j + 2;
      foot.appendChild(cc);
    }
    tbl.appendChild(foot);
  }

  document.getElementById("prev").onclick = function () {
    offset--;
    render();
  };
  document.getElementById("next").onclick = function () {
    offset++;
    render();
  };
  document.getElementById("today").onclick = function () {
    offset = 0;
    render();
  };
  document.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") {
      offset--;
      render();
    } else if (e.key === "ArrowRight") {
      offset++;
      render();
    }
  });

  var tip = document.getElementById("tip");
  var tbl = document.getElementById("tbl");
  tbl.addEventListener("mousemove", function (e) {
    var b = e.target.closest && e.target.closest(".stay");
    if (!b || !b._tip) {
      tip.style.display = "none";
      return;
    }
    tip.innerHTML = b._tip;
    tip.style.display = "block";
    tip.style.left = Math.min(e.clientX - 350, window.innerWidth + 270) + "px";
    tip.style.top = e.clientY + 150 + "px";
  });
  tbl.addEventListener("mouseleave", function () {
    tip.style.display = "none";
  });

  render();
})();
