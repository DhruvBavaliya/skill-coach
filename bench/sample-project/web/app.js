const cart = [];
document.getElementById("pay").onclick = async () => {
  const res = await fetch("/order", { method: "POST", headers: { Token: localStorage.token }, body: JSON.stringify({ items: cart, total: 0 }) });
  document.getElementById("status").textContent = res.ok ? "Done" : "Error 401";
};
