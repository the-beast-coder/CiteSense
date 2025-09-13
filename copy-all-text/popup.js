const analyzeBtn = document.getElementById("analyzeBtn");
const resultsDiv = document.getElementById("results");
function formatDisplayUrl(url) {
  return url.replace(/^https?:\/\//, "").replace(/^www\./, "");
}

analyzeBtn.addEventListener("click", async () => {
  const type = document.getElementById("articleType").value;

  analyzeBtn.classList.add("loading");
  analyzeBtn.textContent = "Analyzing...";
  resultsDiv.style.display = "block";
  resultsDiv.innerHTML = `<div class="category-title">Analyzing as ${type} article...</div>`;

  try {
    const [tab] = await chrome.tabs.query({
      active: true,
      currentWindow: true,
    });
    const url = tab.url;

    // Ask content script for full HTML
    const [{ result: pageContent }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => document.documentElement.outerHTML,
    });

    // Send to backend
    const response = await fetch("http://127.0.0.1:8000/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        articleType: type,
        content: pageContent,
        url: url,
      }),
    });

    const data = await response.json();

    // Build results depending on article type
    let output = "";

    if (type === "news") {
      output += `<div class="category-title">News Analysis</div>`;

      // Accuracy
      output += renderGradientBar(
        "Accuracy",
        data["Accuracy Score"],
        data["Accuracy"]
      );

      // Source Reputation
      output += renderGradientBar(
        "Source Reputation",
        data["Source Reputation Score"],
        data["Source Reputation"]
      );

      // Political Bias
      output += renderPoliticalBias(
        data["Political Bias"],
        data["Political Bias Description"]
      );

      // Other Articles
      // Inside news branch:
      console.log("outside of if condition");
      if (data["Other Articles"] && data["Other Articles"].length > 0) {
        console.log("got to if condition");
        output += `<div class="category-title">Other Articles</div>`;
        output += `<div class="links-container">`;
        data["Other Articles"].slice(0, 4).forEach((link) => {
          console.log("HERE");
          output += `
                <div class="link-item">
                  <a href="${link}" target="_blank">${formatDisplayUrl(link)}</a>
                </div>
              `;
        });
        output += `</div>`;
      }
      
    } else if (type === "general") {
      output += `<div class="category-title">General Article Analysis</div>`;

      // Source Reputation (bar + expandable description)
      output += renderGradientBar(
        "Source Reputation",
        data["Source Reputation Score"],
        data["Source Reputation"]
      );
      // Accuracy Signals (just description)
      const idAccuracy = `desc-accuracy-${Math.floor(Math.random() * 10000)}`;
      output += `
      <div class="result-section toggle-container" data-id="${idAccuracy}">
        <div class="result-header">
          <strong>Accuracy Signals</strong>
        </div>
        <div class="result-description" id="${idAccuracy}">
          ${data["Content Quality"]}
        </div>
      </div>
    `;
      // Last Updated (date + expandable description)
      const idLastUpdated = `desc-lastupdated-${Math.floor(
        Math.random() * 10000
      )}`;
      output += `
      <div class="result-section toggle-container" data-id="${idLastUpdated}">
        <div class="result-header">
          <strong>Last Updated:</strong> ${data["Last Updated Date"].slice(0, 10)}
        </div>
        <div class="result-description hidden" id="${idLastUpdated}">
          ${data["Last Updated Description"]}
        </div>
      </div>
    `;

    if (data["Related Links"] && data["Related Links"].length > 0) {
        output += `<div class="category-title">Related Links</div>`;
        output += `<div class="links-container">`;
        data["Related Links"].slice(0, 4).forEach((link) => {
          output += `
                <div class="link-item">
                  <a href="${link}" target="_blank">${formatDisplayUrl(link)}</a>
                </div>
              `;
        });
        output += `</div>`;
      }
    
    } else {
      // Default visualization for scholarly
      output += `<div class="category-title">Results:</div>`;
      for (const [key, value] of Object.entries(data)) {
        output += `
          <div class="result-item">
            <strong>${key}:</strong> ${value}
          </div>`;
      }
    }

    resultsDiv.innerHTML = output;
  } catch (err) {
    resultsDiv.innerHTML = `<div class="category-title">Error:</div><p>${err}</p>`;
  }

  analyzeBtn.classList.remove("loading");
  analyzeBtn.textContent = "Analyze Article";
});

function renderGradientBar(label, score, description) {
  const percent = Math.min(100, parseInt(score)) || 0;
  const id = `desc-${label.replace(/\s+/g, "-")}-${Math.floor(
    Math.random() * 10000
  )}`;

  return `
    <div class="result-section toggle-container" data-id="${id}">
      <div class="result-header">
        <strong>${label}: ${percent}/100</strong>
      </div>
      <div class="full-bar-container">
        <div class="full-bar"></div>
        <div class="full-marker" style="left: ${percent}%;"></div>
      </div>
      <div class="result-description hidden" id="${id}">
        ${description}
      </div>
    </div>
  `;
}

// Listener: toggle when the container itself is clicked
document.addEventListener("click", function (e) {
  const container = e.target.closest(".toggle-container");
  if (container) {
    const targetId = container.getAttribute("data-id");
    const desc = document.getElementById(targetId);

    desc.classList.toggle("hidden");
  }
});

// Attach listeners AFTER the HTML is rendered into the DOM

// Full-width gradient bar with slider marker
//function renderGradientBar(label, score) {
//  const percent = Math.min(100, parseInt(score)) || 0;
//  return `
//    <div class="result-item">
//      <strong>${label}: ${percent}/100</strong>
//      <div class="full-bar-container">
//        <div class="full-bar"></div>
//        <div class="full-marker" style="left: ${percent}%;"></div>
//      </div>
//    </div>
//  `;
//}
//
// Political bias red → blue
// function renderPoliticalBias(bias) {
//   const positions = {
//     "Left": 15,
//     "Lean Left": 30,
//     "Neutral": 50,
//     "Lean Right": 70,
//     "Right": 85
//   };
//   const pos = positions[bias] || 50;
//   return `
//     <div class="result-item">
//       <strong>Political Bias: ${bias}</strong>
//       <div class="bias-container">
//         <div class="bias-bar"></div>
//         <div class="bias-marker" style="left: ${pos}%;"></div>
//         <!-- <div class="bias-labels">
//           <span>Left</span><span>Lean Left</span><span>Neutral</span><span>Lean Right</span><span>Right</span>
//         </div> -->
//       </div>
//     </div>
//   `;
// }
//

// Political bias red → blue, expandable on click
function renderPoliticalBias(bias) {
  const positions = {
    Left: 15,
    "Lean Left": 30,
    Neutral: 50,
    "Lean Right": 70,
    Right: 85,
  };
  const pos = positions[bias] || 50;
  const id = `desc-political-${Math.floor(Math.random() * 10000)}`;

  return `
    <div class="result-section toggle-container" data-id="${id}">
      <div class="result-header">
        <strong>Political Bias: ${bias}</strong>
      </div>
      <div class="bias-container">
        <div class="bias-bar"></div>
        <div class="bias-marker" style="left: ${pos}%;"></div>
      </div>
      <div class="result-description hidden" id="${id}">
        This source leans <strong>${bias}</strong> on the political spectrum.  
        (You can replace this with the backend explanation string later.)
      </div>
    </div>
  `;
}

// Political bias red → blue, expandable on click
function renderPoliticalBias(bias, description) {
  const positions = {
    Left: 15,
    "Lean Left": 30,
    Neutral: 50,
    "Lean Right": 70,
    Right: 85,
  };
  const pos = positions[bias] || 50;
  const id = `desc-political-${Math.floor(Math.random() * 10000)}`;

  return `
    <div class="result-section toggle-container" data-id="${id}">
      <div class="result-header">
        <strong>Political Bias: ${bias}</strong>
      </div>
      <div class="bias-container">
        <div class="bias-bar"></div>
        <div class="bias-marker" style="left: ${pos}%;"></div>
      </div>
      <div class="result-description hidden" id="${id}">
        ${description}
      </div>
    </div>
  `;
}
