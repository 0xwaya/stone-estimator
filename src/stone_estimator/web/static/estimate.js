(function () {
  function exactSqFt(lengthIn, depthIn) {
    return (lengthIn * depthIn) / 144;
  }

  function roundHalfUp(area) {
    var milli = Math.round(area * 1000);
    var whole = Math.floor(milli / 1000);
    var frac = milli - whole * 1000;
    if (frac >= 500) return whole + 1;
    return whole < 0 ? 0 : whole;
  }

  function exactText(lengthIn, depthIn) {
    var exact = (lengthIn * depthIn) / 144;
    var rounded = Math.round(exact * 1000) / 1000;
    return String(rounded);
  }

  function numberValue(input) {
    if (!input) return NaN;
    var value = String(input.value || "").trim();
    if (!value) return NaN;
    var amount = Number(value);
    return amount > 0 ? amount : NaN;
  }

  function setupPieces() {
    var list = document.getElementById("piece-list");
    var add = document.getElementById("add-piece");
    var template = document.getElementById("piece-template");
    var note = document.getElementById("size-note");
    var splash = document.getElementById("backsplash_height_in");
    if (!list) return;

    function rows() {
      return list.querySelectorAll("[data-piece]");
    }

    function renderSize() {
      if (!note) return;
      var parts = [];
      var total = 0;
      var lengths = 0;
      var count = 0;
      rows().forEach(function (row, index) {
        var lengthIn = numberValue(row.querySelector("[name=piece_length_in]"));
        var depthIn = numberValue(row.querySelector("[name=piece_depth_in]"));
        if (!isFinite(lengthIn) || !isFinite(depthIn)) return;
        var exact = exactSqFt(lengthIn, depthIn);
        total += exact;
        lengths += lengthIn;
        count += 1;
        parts.push(
          "Piece " +
            (index + 1) +
            " " +
            lengthIn +
            " × " +
            depthIn +
            " in (" +
            exactText(lengthIn, depthIn) +
            " sq ft)"
        );
      });
      var height = numberValue(splash);
      if (isFinite(height) && lengths > 0) {
        var splashExact = exactSqFt(lengths, height);
        total += splashExact;
        parts.push(
          "Backsplash " +
            lengths +
            " × " +
            height +
            " in (" +
            exactText(lengths, height) +
            " sq ft)"
        );
      }
      if (!count) {
        note.textContent = "Enter length and depth in inches. Square feet are calculated for you.";
        return;
      }
      note.textContent = roundHalfUp(total) + " sq ft. " + parts.join("; ") + ".";
    }

    function bindRemove(row) {
      var button = row.querySelector("[data-remove-piece]");
      if (!button || button.dataset.bound === "1") return;
      button.dataset.bound = "1";
      button.addEventListener("click", function () {
        if (rows().length === 1) {
          row.querySelectorAll("input").forEach(function (input) {
            input.value = input.name === "piece_depth_in" ? "25.5" : "";
          });
        } else {
          row.remove();
        }
        renderSize();
      });
    }

    rows().forEach(bindRemove);
    list.addEventListener("input", renderSize);
    if (splash) splash.addEventListener("input", renderSize);
    if (add && template && template.content) {
      add.addEventListener("click", function () {
        list.appendChild(template.content.cloneNode(true));
        bindRemove(list.lastElementChild);
        var length = list.lastElementChild.querySelector("[name=piece_length_in]");
        if (length) length.focus();
        renderSize();
      });
    }
    renderSize();
  }

  function setupBookPrice() {
    var book = document.getElementById("tenant_id");
    if (book && book.form) {
      book.addEventListener("change", function () {
        var filled = document.getElementById("installed_price");
        if (filled) filled.value = "";
        book.form.method = "get";
        book.form.action = "/estimate";
        book.form.submit();
      });
    }
    var node = document.getElementById("book-prices");
    var material = document.getElementById("material_category");
    var output = document.getElementById("book-price");
    var priceInput = document.getElementById("installed_price");
    if (!node || !material || !output) return;
    var prices = [];
    try {
      prices = JSON.parse(node.textContent);
    } catch (err) {
      return;
    }

    function bandFor(category) {
      for (var i = 0; i < prices.length; i += 1) {
        if (prices[i].category === category) return prices[i];
      }
      return null;
    }

    function render() {
      var band = bandFor(material.value);
      if (!band || !band.min || !band.max) {
        output.textContent = band
          ? "No book price is on file for " + band.label + "."
          : "No book price is on file for this material.";
        if (priceInput && priceInput.getAttribute("data-book-filled") === "1") {
          priceInput.value = "";
          priceInput.removeAttribute("data-book-value");
        }
        return;
      }
      var thick = band.thickness ? " (" + band.thickness + ")" : "";
      output.textContent =
        "Book price for " + band.label + ": $" + band.min + "–$" + band.max + " per sq ft" + thick + ".";
      if (priceInput && priceInput.getAttribute("data-book-filled") === "1") {
        priceInput.value = band.min;
        priceInput.setAttribute("data-book-value", band.min);
      }
    }

    if (priceInput) {
      priceInput.addEventListener("input", function () {
        if (priceInput.value !== priceInput.getAttribute("data-book-value")) {
          priceInput.removeAttribute("data-book-filled");
        }
      });
    }
    material.addEventListener("change", render);
  }

  function setupTierChoice() {
    var buttons = document.querySelectorAll("button.option[data-tier]");
    var price = document.getElementById("installed_price");
    var color = document.getElementById("material_name");
    var status = document.getElementById("tier-choice");
    var firm = document.querySelector(".firm .price");
    if (!buttons.length) return;
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        buttons.forEach(function (other) {
          other.classList.remove("is-selected");
          other.setAttribute("aria-pressed", "false");
        });
        button.classList.add("is-selected");
        button.setAttribute("aria-pressed", "true");
        if (price && button.dataset.rate) {
          price.value = button.dataset.rate;
          price.removeAttribute("data-book-filled");
          price.removeAttribute("data-book-value");
        }
        if (color && button.dataset.color) color.value = button.dataset.color;
        if (firm && button.dataset.total) firm.textContent = button.dataset.total;
        if (status) {
          var label = button.dataset.tierLabel || button.dataset.tier;
          var named = button.dataset.color ? " (" + button.dataset.color + ")" : "";
          var rate = button.dataset.rate ? " at $" + button.dataset.rate + " per sq ft" : "";
          status.textContent = "Using the " + label + " option" + named + rate + ".";
        }
        if (price) price.focus();
      });
    });
  }

  function setupQuotes() {
    var storageKey = "stoneEstimator.apiKey";
    var keyInput = document.getElementById("api-key");
    var status = document.getElementById("quote-status");
    var actions = document.getElementById("quote-actions");
    var requestNode = document.getElementById("estimate-request");
    if (!keyInput || !status || !actions) return;

    var quoteId = null;
    var approved = false;

    try {
      var saved = sessionStorage.getItem(storageKey);
      if (saved) keyInput.value = saved;
    } catch (err) {
      /* sessionStorage can be blocked. The key is simply not restored. */
    }

    function remember() {
      var value = keyInput.value.trim();
      try {
        if (value) sessionStorage.setItem(storageKey, value);
        else sessionStorage.removeItem(storageKey);
      } catch (err) {
        /* ignore */
      }
    }

    function say(message, isError) {
      status.textContent = message;
      status.className = isError ? "is-error" : "";
    }

    function keyOrWarn() {
      remember();
      var value = keyInput.value.trim();
      if (!value) {
        say("Enter the API key for this price book.", true);
        keyInput.focus();
        return "";
      }
      return value;
    }

    function payload() {
      if (!requestNode) return null;
      try {
        return JSON.parse(requestNode.textContent);
      } catch (err) {
        return null;
      }
    }

    function placeholdersLeft(body) {
      var customer = body.customer || {};
      return (
        customer.name === actions.dataset.placeholderName ||
        body.project_name === actions.dataset.placeholderProject ||
        body.project_address === actions.dataset.placeholderAddress
      );
    }

    function formatMoney(cents) {
      var sign = cents < 0 ? "-" : "";
      var abs = Math.abs(cents);
      var dollars = Math.floor(abs / 100);
      var remainder = String(abs % 100).padStart(2, "0");
      return sign + "$" + dollars.toLocaleString("en-US") + "." + remainder;
    }

    async function readDetail(response) {
      try {
        var body = await response.json();
        if (body && typeof body.detail === "string") return body.detail;
      } catch (err) {
        /* not JSON */
      }
      if (response.status === 503) {
        return "Quotes can't be saved right now because the database isn't available. You can still run an estimate on this page.";
      }
      return "That request didn't go through.";
    }

    async function callApi(path, options) {
      var key = keyOrWarn();
      if (!key) return null;
      var headers = { "X-API-Key": key };
      if (options.body) headers["Content-Type"] = "application/json";
      var response;
      try {
        response = await fetch(path, {
          method: options.method,
          headers: headers,
          body: options.body ? JSON.stringify(options.body) : undefined,
        });
      } catch (err) {
        say("The network request failed. Try again.", true);
        return null;
      }
      if (!response.ok) {
        say(await readDetail(response), true);
        return null;
      }
      return response;
    }

    document.getElementById("forget-key").addEventListener("click", function () {
      keyInput.value = "";
      remember();
      say("The key was cleared from this tab.");
    });

    keyInput.addEventListener("change", remember);

    document.getElementById("save-quote").addEventListener("click", async function () {
      var body = payload();
      if (!body) {
        say("Run an estimate before saving a quote.", true);
        return;
      }
      if (placeholdersLeft(body)) {
        say(
          "Enter a customer name, project, and address, then run the estimate again before saving.",
          true
        );
        return;
      }
      var response = await callApi("/v1/quotes", { method: "POST", body: body });
      if (!response) return;
      var savedQuote = await response.json();
      quoteId = savedQuote.id;
      approved = savedQuote.status === "approved";
      var total = typeof savedQuote.total_cents === "number" ? formatMoney(savedQuote.total_cents) : "";
      var label = savedQuote.quote_number || savedQuote.id;
      say("Saved draft " + label + (total ? " for " + total : "") + ".");
    });

    document.getElementById("finalize-quote").addEventListener("click", async function () {
      if (!quoteId) {
        say("Save the quote before finalizing it.", true);
        return;
      }
      var response = await callApi("/v1/quotes/" + quoteId + "/approve", { method: "POST" });
      if (!response) return;
      var savedQuote = await response.json();
      approved = savedQuote.status === "approved";
      say(approved ? "Finalized. You can download the PDF." : "Saved, and it is not finalized yet.");
    });

    document.getElementById("download-pdf").addEventListener("click", async function () {
      if (!quoteId) {
        say("Save the quote before downloading the PDF.", true);
        return;
      }
      var path = "/v1/quotes/" + quoteId + "/pdf" + (approved ? "" : "?draft=true");
      var response = await callApi(path, { method: "GET" });
      if (!response) return;
      var blob = await response.blob();
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = "quote-" + quoteId + ".pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      say(approved ? "Downloaded the quote PDF." : "Downloaded a draft PDF. Finalize the quote for a clean copy.");
    });
  }

  setupPieces();
  setupBookPrice();
  setupTierChoice();
  setupQuotes();
})();
