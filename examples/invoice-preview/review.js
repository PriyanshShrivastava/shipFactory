const summary = document.getElementById("summary");
fetch("/shipfactory-fixture.json").then(response => response.json()).then(({records, flags}) => {
  const count = records.length;
  const total = records.reduce((sum, row) => sum + row.amount, 0);
  summary.textContent = count ? count + " invoices" + (flags.show_totals ? " · $" + total + " total" : "") : "No invoices yet";
  for (const item of records) {
    const row = document.createElement("article");
    for (const [tag, value] of [["b", item.number], ["span", "$" + item.amount], ["em", item.status]]) {
      const field = document.createElement(tag);
      field.textContent = value;
      if (value === "Paid") field.className = "paid";
      row.append(field);
    }
    document.getElementById("rows").append(row);
  }
}).catch(() => { summary.textContent = "Fixture unavailable. Start the preview with --seed invoices."; });
