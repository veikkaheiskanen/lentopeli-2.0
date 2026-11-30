const tilinluontilomake = document.getElementById("create-account-form");

if (tilinluontilomake) {
    const vahvistusikkunaElementti = document.getElementById("confirm-account-modal");
    const vahvistusikkuna = new bootstrap.Modal(vahvistusikkunaElementti);

    tilinluontilomake.addEventListener("submit", (tapahtuma) => {
        tapahtuma.preventDefault();

        document.getElementById("confirm-username").textContent =
            document.getElementById("username").value;
        document.getElementById("confirm-email").textContent =
            document.getElementById("email").value;

        vahvistusikkuna.show();
    });

    document.getElementById("confirm-create-button").addEventListener("click", () => {
        vahvistusikkuna.hide();
        alert("Tili luotu!");
        tilinluontilomake.reset();
    });
}