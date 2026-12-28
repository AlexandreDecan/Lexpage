$(document).ready(function () {
    // Ranking: sort by the clicked column, and in the other direction with a second click
    $(".aldp-ranking").each(function () {
        var table = $(this);
        var rows = table.find("tbody tr").get();  // equal values stay in the initial order

        table.on("click", "thead button", function () {
            var header = $(this).closest("th");
            var current = header.attr("aria-sort");
            var ascending = current ? current === "descending" : header.is("[data-first=ascending]");

            function value(row) {
                return Number(row.cells[header.index()].dataset.value);
            }
            table.find("tbody").append(rows.slice().sort(function (a, b) {
                return ascending ? value(a) - value(b) : value(b) - value(a);
            }));
            table.find("th").removeAttr("aria-sort");
            header.attr("aria-sort", ascending ? "ascending" : "descending");
        });
    });

    // Copy a link
    $("[data-copy]").on("click", function () {
        var button = $(this);
        var url = button.attr("data-copy");
        var copy = navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject();
        copy.then(function () {
            button.find("span").attr("class", "fa-solid fa-check");
        }, function () {
            window.prompt("Lien à copier :", url);
        });
    });

    // Counting: save the chosen label at once
    $(".aldp-count select").on("change", function () {
        this.form.submit();
    });

    // Message for the forum: it can float at the bottom of the screen, to read the page while writing
    var message = $(".aldp-message");
    message.on("click", ".aldp-float", function () {
        message.toggleClass("aldp-floating").removeClass("aldp-folded");
    }).on("click", ".aldp-fold", function () {
        message.toggleClass("aldp-folded");
    });

    // Its changes are only saved when it is posted
    var submitted = false;
    message.find("form").on("submit", function () { submitted = true; });
    window.addEventListener("beforeunload", function (e) {
        var text = message.find("textarea").get(0);
        if (text && !submitted && text.value !== text.defaultValue) {
            e.preventDefault();
        }
    });
});
