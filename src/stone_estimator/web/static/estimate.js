(function () {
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
      say("Enter a customer name, project, and address, then run the estimate again before saving.", true);
      return;
    }
    var response = await callApi("/v1/quotes", { method: "POST", body: body });
    if (!response) return;
    var saved = await response.json();
    quoteId = saved.id;
    approved = saved.status === "approved";
    var total = typeof saved.total_cents === "number" ? formatMoney(saved.total_cents) : "";
    var label = saved.quote_number || saved.id;
    say("Saved draft " + label + (total ? " for " + total : "") + ".");
  });

  document.getElementById("finalize-quote").addEventListener("click", async function () {
    if (!quoteId) {
      say("Save the quote before finalizing it.", true);
      return;
    }
    var response = await callApi("/v1/quotes/" + quoteId + "/approve", { method: "POST" });
    if (!response) return;
    var saved = await response.json();
    approved = saved.status === "approved";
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
})();
