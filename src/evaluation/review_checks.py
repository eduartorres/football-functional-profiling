"""
Análisis complementarios pedidos en la revisión del asesor (capítulo 7 del documento).

1. Asociación con la posición fina: NMI, AMI (Vinh et al., 2010), NMI máxima alcanzable y coeficiente de
   incertidumbre U(perfil | posición), con intervalos bootstrap por jugador, en reserva y temporada completa.
2. Cercanía a una posición agrupada: acierto de asignar a cada posición fina su perfil mayoritario y
   jugadores que no siguen la mayoría (temporada completa).
3. Asociación con el equipo: NMI, AMI, NMI máxima alcanzable y V de Cramér corregida.
4. Línea base de indicadores por 90 sin ajuste agrupada con la misma configuración (fila nueva de la
   sensibilidad): asociación con el equipo y con la posición fina.
5. Replicación sin pase de cabeza ni pase filtrado, las dos categorías con menor acuerdo entre proveedores.
   Además, jugadores de frontera: cociente entre la distancia al centroide propio y al segundo más cercano.
6. Casos de reemplazo: diferencia media de pertinencia con IC bootstrap y prueba de equivalencia (TOST)
   con margen de ±0,10.

Salida: data/processed/evaluation/review_checks.json
"""

from __future__ import annotations

import json
import pickle

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import (
    adjusted_mutual_info_score,
    adjusted_rand_score,
    mutual_info_score,
    normalized_mutual_info_score,
    silhouette_score,
)

from src.config import load_config, path
from src.evaluation import replication as rp
from src.evaluation.common import Standardizer, fitted_model, selected, transformer, window
from src.models import clustering as cl
from src.models.representation import BASELINE_COLUMNS, Transformer

N_BOOT = 1000
MARGIN = 0.10


def entropy(x) -> float:
    """Entropía en nats de una variable categórica."""
    p = pd.Series(x).value_counts(normalize=True).to_numpy()
    return float(-(p * np.log(p)).sum())


def association(lab, ref) -> dict:
    """NMI, AMI, NMI máxima alcanzable dado el número de categorías y U(perfil | referencia)."""
    lab, ref = np.asarray(lab), np.asarray(ref)
    mi, hp, hr = mutual_info_score(ref, lab), entropy(lab), entropy(ref)
    return {
        "nmi": float(normalized_mutual_info_score(ref, lab)),
        "ami": float(adjusted_mutual_info_score(ref, lab)),
        # máximo cuando el perfil queda determinado por la referencia (I = H(perfil))
        "nmi_max": float(2 * min(hp, hr) / (hp + hr)),
        "u_profile_given_ref": float(mi / hp),
    }


def boot_ci(lab, ref, seed: int) -> dict:
    """Intervalos al 95 % de las medidas de asociación con remuestreo bootstrap por jugador."""
    rng = np.random.default_rng(seed)
    lab, ref = np.asarray(lab), np.asarray(ref)
    draws = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(lab), len(lab))
        a = association(lab[i], ref[i])
        draws.append([a["nmi"], a["ami"], a["u_profile_given_ref"]])
    lo, hi = np.percentile(np.array(draws), [2.5, 97.5], axis=0)
    return {
        f"{m}_ci95": [float(lo[j]), float(hi[j])] for j, m in enumerate(["nmi", "ami", "u_profile_given_ref"])
    }


def majority_mapping(full: pd.DataFrame) -> dict:
    """Acierto de una regla que asigna a cada posición fina su perfil mayoritario."""
    t = pd.crosstab(full.fine_group, full.profile)
    major = t.idxmax(axis=1)
    hit = full.profile.to_numpy() == full.fine_group.map(major).to_numpy()
    off = full[~hit]
    return {
        "accuracy": float(hit.mean()),
        "n_outside_majority": int((~hit).sum()),
        "majority_profile_by_position": {k: int(v) for k, v in major.items()},
        "outside_majority_by_position_and_profile": {
            f"{g}->{p}": int(n) for (g, p), n in off.groupby(["fine_group", "profile"]).size().items()
        },
    }


def frontier(full: pd.DataFrame, rep: str, conf: dict, seed: int) -> dict:
    """Jugadores cerca de la frontera entre dos perfiles en la solución de la temporada completa (D24)."""
    d = window("full")
    T0: Transformer = pickle.loads((path("models") / f"transformer_{rep}.pkl").read_bytes())
    T = Transformer(rep, scaler=T0.scaler, variance=T0.variance).fit(d)
    X = T.transform(d)
    _, labels = cl.fit(conf, X, seed)
    order = d.groupby(labels).loc_depth.mean().sort_values().index
    cent = np.vstack([X[labels == old].mean(axis=0) for old in order])
    D = np.linalg.norm(X[:, None] - cent[None], axis=2)
    srt = np.sort(D, axis=1)
    ratio = srt[:, 0] / srt[:, 1]
    second = np.argsort(D, axis=1)[:, 1] + 1
    out = {
        "share_ratio_above_0_8": float((ratio > 0.8).mean()),
        "share_ratio_above_0_9": float((ratio > 0.9).mean()),
    }
    for name in ["M. Hamšík", "M. Diamé"]:
        i = int(np.where(d.short_name == name)[0][0])
        out[name] = {
            "profile": int(full.profile[full.short_name == name].iloc[0]),
            "second_profile": int(second[i]),
            "distance_ratio": float(ratio[i]),
        }
    return out


def replacement_tests(seed: int) -> dict:
    """Diferencia de pertinencia entre la consulta funcional y la búsqueda por posición en los 30 casos."""
    out = {}
    for name, f in [("pca", "replacement_cases.csv"), ("full_space", "replacement_cases_full_space.csv")]:
        R = pd.read_csv(path("evaluation") / f)
        d = (R.pertinent_share_functional - R.pertinent_share_baseline).to_numpy()
        rng = np.random.default_rng(seed)
        boots = np.array([rng.choice(d, len(d)).mean() for _ in range(10_000)])
        # TOST pareada: la diferencia está dentro de ±MARGIN si ambas pruebas unilaterales rechazan
        se = d.std(ddof=1) / np.sqrt(len(d))
        t_low = (d.mean() + MARGIN) / se
        t_up = (d.mean() - MARGIN) / se
        p_low = 1 - stats.t.cdf(t_low, len(d) - 1)
        p_up = stats.t.cdf(t_up, len(d) - 1)
        out[name] = {
            "n_cases": int(len(d)),
            "mean_difference": float(d.mean()),
            "ci95_bootstrap": [float(x) for x in np.percentile(boots, [2.5, 97.5])],
            "ci90_bootstrap": [float(x) for x in np.percentile(boots, [5, 95])],
            "tost_margin": MARGIN,
            "tost_p": float(max(p_low, p_up)),
        }
    return out


def main() -> None:
    cfg = load_config()
    seed = cfg["project"]["seed"]
    rep, conf = selected()
    h1, h2 = window("h1"), window("h2")
    full = pd.read_parquet(path("models") / "profiles_full_assignments.parquet")
    T = transformer(rep)
    model, _ = fitted_model(rep, conf, T.transform(h1))
    lab2 = model.predict(T.transform(h2))
    res = {"n_bootstrap": N_BOOT}

    # 1 y 3. asociación con la posición fina y con el equipo
    for win, lab, d in [("reserve", lab2, h2), ("full", full.profile.to_numpy(), full)]:
        res[f"position_{win}"] = {
            **association(lab, d.fine_group),
            **boot_ci(lab, d.fine_group.to_numpy(), seed),
        }
        res[f"team_{win}"] = {
            **association(lab, d.main_team_id),
            "cramers_v_corrected": cl.cramers_v(lab, d.main_team_id.to_numpy()),
        }

    # 2. cercanía a una posición agrupada
    res["majority_mapping_full"] = majority_mapping(full)

    # 4. línea base de indicadores por 90 sin ajuste, con la misma configuración (temporada completa)
    base = window("full")
    Xb = Standardizer(BASELINE_COLUMNS).fit(base).transform(base)
    _, labb = fitted_model(rep, conf, Xb)
    ref = full.set_index(["player_id", "competition_file"]).profile
    refb = ref.reindex(pd.MultiIndex.from_frame(base[["player_id", "competition_file"]])).to_numpy()
    res["baseline_p90_full"] = {
        "n": len(base),
        "silhouette": float(silhouette_score(Xb, labb)),
        "ari_with_reference": float(adjusted_rand_score(refb, labb)),
        "team": {
            **association(labb, base.main_team_id),
            "cramers_v_corrected": cl.cramers_v(labb, base.main_team_id.to_numpy()),
        },
        "position": association(labb, base.fine_group),
    }

    # 5. replicación sin las dos categorías con menor acuerdo entre proveedores
    hc = cfg["composition"]["zero_replacement_counts"]
    cats = [c for c in rp.CATS if c not in ("pase_cabeza", "pase_filtrado")]
    m = rp.linked_players(hc)
    W, S = rp.provider_views(m, hc, cats)
    _, _, congr, kw, ks, _, _ = rp.congruence_and_ari(W, S, conf["k"], seed, cats)
    res["replication_without_head_and_through_pass"] = {
        "categories": cats,
        "n_players": len(m),
        "tucker_congruence": congr,
        "ari_own_clusterings": float(adjusted_rand_score(kw.labels_, ks.labels_)),
    }

    res["frontier_full"] = frontier(full, rep, conf, seed)

    # 6. casos de reemplazo
    res["replacement"] = replacement_tests(seed)

    (path("evaluation") / "review_checks.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
