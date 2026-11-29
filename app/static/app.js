// Пересчёт «Расхода» и «Суммы» прямо при вводе, без обращения к серверу.
// Сервер пересчитывает те же значения при сохранении и остаётся источником правды.

function parseNum(text) {
  if (!text) return null;
  const cleaned = String(text).replace(/\s|\u00a0/g, "").replace(",", ".");
  if (!cleaned) return null;
  const value = Number(cleaned);
  return Number.isFinite(value) ? value : null;
}

function group(number, decimals, keepZeros) {
  let text = number.toFixed(decimals);
  if (!keepZeros) text = text.replace(/\.?0+$/, "");
  if (text === "-0") text = "0";
  const [integer, fraction] = text.split(".");
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return fraction ? `${grouped},${fraction}` : grouped;
}

function fmtQty(value) {
  if (value === null) return "—";
  return group(Math.round(value * 1000) / 1000, 3, false);
}

function fmtMoney(value) {
  if (value === null) return "—";
  return group(Math.round(value * 100) / 100, 2, true);
}

function rowValue(row, field) {
  const input = row.querySelector(`input[name^="${field}-"]`);
  return input ? parseNum(input.value) : null;
}

function recalcRow(row) {
  const prev = rowValue(row, "prev");
  const cur = rowValue(row, "cur");
  const rate = rowValue(row, "rate");
  const debt = rowValue(row, "debt");
  const penalty = rowValue(row, "penalty");

  const consumption = prev === null || cur === null ? null : cur - prev;
  let amount = null;
  if (consumption !== null && rate !== null) {
    amount = Math.round((consumption * rate + (debt || 0) + (penalty || 0)) * 100) / 100;
  }

  const consCell = row.querySelector('[id^="cons-"]');
  if (consCell) consCell.textContent = fmtQty(consumption);
  const amountCell = row.querySelector('[id^="amt-"]');
  if (amountCell) amountCell.textContent = fmtMoney(amount);
}

function toggleCustomBank(select) {
  const row = select.closest("tr");
  const box = row && row.querySelector('input[name^="bank_new-"]');
  if (!box) return;
  box.classList.toggle("hidden", select.value !== "__custom__");
}

document.addEventListener("input", (event) => {
  const row = event.target.closest ? event.target.closest('tr[data-calc]') : null;
  if (row) recalcRow(row);
});

document.addEventListener("change", (event) => {
  if (event.target.matches && event.target.matches('select[name^="bank-"]')) {
    toggleCustomBank(event.target);
  }
});

document.addEventListener("submit", (event) => {
  const message = event.target.dataset ? event.target.dataset.confirm : null;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll('select[name^="bank-"]').forEach(toggleCustomBank);
  const fillPrev = document.getElementById("fill-prev");
  if (fillPrev) {
    fillPrev.addEventListener("click", () => {
      document.querySelectorAll("tr[data-calc]").forEach((row) => {
        const input = row.querySelector('input[name^="prev-"]');
        if (input && input.dataset.expected && !input.value.trim()) {
          input.value = input.dataset.expected;
        }
        recalcRow(row);
      });
    });
  }
});
