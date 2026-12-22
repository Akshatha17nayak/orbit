const counter = document.getElementByID("count");
document.querySelector("#add").addEventListener("click", () => {
  counter.textContent = String(Number(counter.textContent) + 1);
});
