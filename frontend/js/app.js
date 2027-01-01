const SEARCH_RESULT_LIMIT = 3;
const MAX_CARD_GENRES = 3;

const elements = {
  searchSection: document.getElementById("movieSearchSection"),
  searchForm: document.getElementById("movieSearchForm"),
  searchInput: document.getElementById("movieSearchInput"),
  searchButton: document.getElementById("movieSearchButton"),
  searchStatus: document.getElementById("movieSearchStatus"),
  searchResults: document.getElementById("movieSearchResults"),

  detailsSection: document.getElementById("movieDetailsSection"),
  detailsBackdrop: document.getElementById("movieDetailsBackdrop"),
  detailsPoster: document.getElementById("movieDetailsPoster"),
  detailsTitle: document.getElementById("movieDetailsTitle"),
  detailsTagline: document.getElementById("movieDetailsTagline"),
  detailsFacts: document.getElementById("movieDetailsFacts"),
  detailsGenres: document.getElementById("movieDetailsGenres"),
  detailsOverview: document.getElementById("movieDetailsOverview"),
  detailsTmdbLink: document.getElementById("movieDetailsTmdbLink"),
  changeMovieButton: document.getElementById("changeMovieButton"),

  estimateForm: document.getElementById("weekendEstimateForm"),
  previewGrossInput: document.getElementById("previewGrossInput"),
  previewStartTimeSelect: document.getElementById("previewStartTimeSelect"),
  distributorSelect: document.getElementById("distributorSelect"),
  earlyScreeningsCheckbox: document.getElementById("earlyScreeningsCheckbox"),
  estimateButton: document.getElementById("weekendEstimateButton"),
  estimateError: document.getElementById("weekendEstimateError"),
  estimateResult: document.getElementById("weekendEstimateResult"),
  estimateMovieTitle: document.getElementById("weekendEstimateMovieTitle"),
  estimateAmount: document.getElementById("weekendEstimateAmount"),
  estimateRange: document.getElementById("weekendEstimateRange"),
  estimateDetails: document.getElementById("weekendEstimateDetails")
};

const usdFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0
});

let selectedMovie = null;
let latestSearchRequestId = 0;

elements.searchForm.addEventListener("submit", handleSearchSubmit);
elements.changeMovieButton.addEventListener("click", showMovieSearch);
elements.estimateForm.addEventListener("input", hideEstimateFeedback);
elements.estimateForm.addEventListener("change", hideEstimateFeedback);
elements.estimateForm.addEventListener("submit", handleEstimateSubmit);
loadModelOptions();

// Shared helpers

async function getApiErrorMessage(response, fallbackMessage) {
  try {
    const { detail } = await response.json();
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && typeof detail[0]?.msg === "string") {
      return detail[0].msg.replace(/^Value error, /, "");
    }
  } catch {
    // The response body was not JSON; fall back to the generic message.
  }
  return fallbackMessage;
}

async function fetchJson(url, options, fallbackErrorMessage) {
  const response = await fetch(url, options);
  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response, fallbackErrorMessage));
  }
  return response.json();
}

function buildElement(tagName, className, textContent) {
  const element = document.createElement(tagName);
  if (className) element.className = className;
  if (textContent !== undefined) element.textContent = textContent;
  return element;
}

function buildPoster(posterUrl, movieTitle, className) {
  if (!posterUrl) {
    return buildElement("div", `${className} flex items-center justify-center text-xs text-slate-500`, "No poster");
  }
  const poster = buildElement("img", className);
  poster.src = posterUrl;
  poster.alt = `${movieTitle} poster`;
  poster.loading = "lazy";
  return poster;
}

function buildGenreChip(genreName) {
  return buildElement(
    "li",
    "text-[10px] font-semibold uppercase tracking-wide bg-slate-800 text-slate-300 rounded-full px-2 py-0.5",
    genreName
  );
}

function formatRating(movie) {
  return movie.vote_count ? `★ ${movie.vote_average.toFixed(1)}` : null;
}

function formatRuntime(runtimeMinutes) {
  if (!runtimeMinutes) return null;
  const hours = Math.floor(runtimeMinutes / 60);
  const minutes = runtimeMinutes % 60;
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
}

function formatReleaseDate(isoDate) {
  if (!isoDate) return null;
  const releaseDate = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(releaseDate.getTime())) return isoDate;
  return releaseDate.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

// Estimate form options (kept in sync with the model via the API)

function fillSelect(selectElement, values) {
  selectElement.append(...values.map((value) => {
    const option = buildElement("option", undefined, value);
    option.value = value;
    return option;
  }));
}

async function loadModelOptions() {
  try {
    const options = await fetchJson("/api/model", undefined, "Could not load form options.");
    fillSelect(elements.previewStartTimeSelect, options.preview_start_times);
    fillSelect(elements.distributorSelect, options.distributors);
  } catch {
    // The selects keep their "Not sure" option; the model handles unknown values.
  }
}

// Movie search

function setSearchStatus(message, isError = false) {
  elements.searchStatus.textContent = message;
  elements.searchStatus.classList.toggle("text-red-400", isError);
  elements.searchStatus.classList.toggle("text-slate-400", !isError);
  elements.searchStatus.hidden = !message;
}

async function handleSearchSubmit(event) {
  event.preventDefault();
  const searchQuery = elements.searchInput.value.trim();
  if (!searchQuery) {
    setSearchStatus("Enter a movie title to search.", true);
    return;
  }

  // Ignore responses from older searches if the user searches again quickly.
  const searchRequestId = ++latestSearchRequestId;
  elements.searchResults.replaceChildren();
  setSearchStatus("Searching…");
  elements.searchButton.disabled = true;

  try {
    const queryString = new URLSearchParams({ query: searchQuery, limit: String(SEARCH_RESULT_LIMIT) });
    const { results: movies } = await fetchJson(`/api/movies/search?${queryString}`, undefined, "Search failed. Try again.");
    if (searchRequestId !== latestSearchRequestId) return;

    if (movies.length === 0) {
      setSearchStatus(`No movies found for “${searchQuery}”.`);
      return;
    }
    setSearchStatus("");
    elements.searchResults.replaceChildren(...movies.map(buildSearchResultCard));
  } catch (error) {
    if (searchRequestId === latestSearchRequestId) setSearchStatus(error.message, true);
  } finally {
    if (searchRequestId === latestSearchRequestId) elements.searchButton.disabled = false;
  }
}

function buildSearchResultCard(movie) {
  const cardButton = buildElement(
    "button",
    "w-full h-full text-left bg-slate-950 border border-slate-800 rounded-xl overflow-hidden hover:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 transition"
  );
  cardButton.type = "button";
  cardButton.addEventListener("click", () => selectMovie(movie.tmdb_id, cardButton));

  const cardBody = buildElement("div", "p-3");
  const subtitle = [movie.release_year ?? "Release TBA", formatRating(movie)].filter(Boolean).join(" · ");
  const genreList = buildElement("ul", "flex flex-wrap gap-1 mt-2");
  genreList.append(...movie.genres.slice(0, MAX_CARD_GENRES).map(buildGenreChip));
  cardBody.append(
    buildElement("h3", "text-sm font-bold text-white leading-snug", movie.title),
    buildElement("p", "text-xs text-slate-400 mt-0.5", subtitle),
    genreList
  );

  cardButton.append(buildPoster(movie.poster_url, movie.title, "w-full aspect-[2/3] object-cover bg-slate-800"), cardBody);
  const listItem = buildElement("li");
  listItem.append(cardButton);
  return listItem;
}

// Movie details

async function selectMovie(tmdbId, cardButton) {
  setSearchStatus("Loading movie details…");
  cardButton.disabled = true;
  try {
    selectedMovie = await fetchJson(`/api/movies/${tmdbId}`, undefined, "Could not load movie details.");
    setSearchStatus("");
    showMovieDetails(selectedMovie);
  } catch (error) {
    setSearchStatus(error.message, true);
  } finally {
    cardButton.disabled = false;
  }
}

function showMovieDetails(movie) {
  elements.detailsBackdrop.style.backgroundImage = movie.backdrop_url ? `url("${movie.backdrop_url}")` : "";

  elements.detailsPoster.hidden = !movie.poster_url;
  if (movie.poster_url) {
    elements.detailsPoster.src = movie.poster_url;
    elements.detailsPoster.alt = `${movie.title} poster`;
  }

  elements.detailsTitle.textContent = movie.release_year ? `${movie.title} (${movie.release_year})` : movie.title;
  elements.detailsTagline.textContent = movie.tagline;
  elements.detailsTagline.hidden = !movie.tagline;

  const ratingWithVotes = movie.vote_count ? `${formatRating(movie)} (${movie.vote_count.toLocaleString()} votes)` : null;
  elements.detailsFacts.textContent = [
    movie.us_certification,
    formatReleaseDate(movie.us_release_date || movie.release_date),
    formatRuntime(movie.runtime_minutes),
    ratingWithVotes,
    movie.collection_name
  ]
    .filter(Boolean)
    .join("  ·  ");

  elements.detailsGenres.replaceChildren(...movie.genres.map(buildGenreChip));
  elements.detailsOverview.textContent = movie.overview || "No overview available.";
  elements.detailsTmdbLink.href = movie.tmdb_url;

  hideEstimateFeedback();
  elements.estimateForm.reset();
  elements.searchSection.hidden = true;
  elements.detailsSection.hidden = false;
  elements.previewGrossInput.focus();
}

function showMovieSearch() {
  selectedMovie = null;
  elements.detailsSection.hidden = true;
  elements.searchSection.hidden = false;
  elements.searchInput.focus();
}

// Weekend estimate

function hideEstimateFeedback() {
  elements.estimateResult.hidden = true;
  elements.estimateError.hidden = true;
}

function showEstimateError(message) {
  elements.estimateError.textContent = message;
  elements.estimateError.hidden = false;
}

function setEstimateLoading(isLoading) {
  elements.estimateButton.textContent = isLoading ? "Calculating..." : "Calculate Weekend Box Office";
  elements.estimateButton.disabled = isLoading;
  for (const input of [elements.previewGrossInput, elements.previewStartTimeSelect, elements.distributorSelect, elements.earlyScreeningsCheckbox]) {
    input.disabled = isLoading;
  }
}

async function handleEstimateSubmit(event) {
  event.preventDefault();
  hideEstimateFeedback();

  const previewGrossUsd = Number(elements.previewGrossInput.value);
  if (!selectedMovie) {
    showEstimateError("Choose a movie first.");
    return;
  }
  if (!Number.isFinite(previewGrossUsd) || previewGrossUsd <= 0) {
    showEstimateError("Enter a positive preview amount.");
    return;
  }

  setEstimateLoading(true);
  try {
    const estimate = await fetchJson(
      "/api/predict",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          movie_title: selectedMovie.title,
          tmdb_id: selectedMovie.tmdb_id,
          preview_gross_usd: previewGrossUsd,
          preview_start_time: elements.previewStartTimeSelect.value || null,
          distributor: elements.distributorSelect.value || null,
          includes_early_screenings: elements.earlyScreeningsCheckbox.checked
        })
      },
      "Check the preview amount and try again."
    );
    elements.estimateMovieTitle.textContent = estimate.movie_title;
    elements.estimateAmount.textContent = usdFormatter.format(estimate.estimated_weekend_gross_usd);
    const hasRange = estimate.low_estimate_usd !== null && estimate.high_estimate_usd !== null;
    elements.estimateRange.textContent = hasRange
      ? `Likely range: ${usdFormatter.format(estimate.low_estimate_usd)} – ${usdFormatter.format(estimate.high_estimate_usd)}`
      : "";
    elements.estimateRange.hidden = !hasRange;
    elements.estimateDetails.textContent = `${estimate.multiplier.toFixed(2)}× the preview gross · model ${estimate.model_version}`;
    elements.estimateResult.hidden = false;
  } catch (error) {
    showEstimateError(error.message);
  } finally {
    setEstimateLoading(false);
  }
}
