// Tìm kiếm trực tiếp (live search) — lọc phần tử ngay khi gõ, không cần tải lại trang.
// Cách dùng: thêm thuộc tính data-live-search="<css-selector-cua-phan-tu-can-loc>" vào ô input.
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("[data-live-search]").forEach(function (input) {
    var targetSelector = input.getAttribute("data-live-search");
    var emptyMsgSelector = input.getAttribute("data-empty-target");

    input.addEventListener("input", function () {
      var query = input.value.trim().toLowerCase();
      var items = document.querySelectorAll(targetSelector);
      var visibleCount = 0;

      items.forEach(function (el) {
        var match = el.textContent.toLowerCase().indexOf(query) !== -1;
        el.style.display = match ? "" : "none";
        if (match) visibleCount++;
      });

      if (emptyMsgSelector) {
        var emptyEl = document.querySelector(emptyMsgSelector);
        if (emptyEl) {
          emptyEl.style.display = visibleCount === 0 && items.length > 0 ? "" : "none";
        }
      }
    });
  });
});
