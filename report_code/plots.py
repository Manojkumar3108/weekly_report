# -*- coding: UTF-8 -*-
import os
from typing import final
import pandas as pd
import datetime as dt
import warnings
import json
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
warnings.filterwarnings("ignore")
class color:
   PURPLE = '\033[95m'
   CYAN = '\033[96m'
   DARKCYAN = '\033[36m'
   BLUE = '\033[94m'
   GREEN = '\033[92m'
   YELLOW = '\033[93m'
   RED = '\033[91m'
   BOLD = '\033[1m'
   UNDERLINE = '\033[4m'
   END = '\033[0m'


def distribution_plot(ps_df, config, show):
    """
    Function to plot the distribution plot of top tow highly influenced parameter of current month.

    Parameters
    -----------
    :param ps_df: preporcessed prepared sand data
    :type ps_df:pandas.DataFrame
    :param gen_config: General configuration file

    Returns
    :return:distribution plot of top two highly influenced parameters
    :rtype: Density plot

    """
    if not isinstance(ps_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")
    if not isinstance(config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")
   

    ps_df_for_plot = ps_df[["date"]+config["High_influence_prop"]]
    # month_label = [ps_df_for_plot["date"].unique()[i]
    #                for i in range(0, len(ps_df_for_plot["date"].unique()))]
    month_label = list(ps_df_for_plot["date"].unique())
    month_1 = ps_df_for_plot[ps_df_for_plot["date"] == month_label[0]]
    month_2 = ps_df_for_plot[ps_df_for_plot["date"] == month_label[1]]
    month_3 = ps_df_for_plot[ps_df_for_plot["date"] == month_label[2]]

    if show:
        for col in ps_df_for_plot.columns:
            if col != "date":
                plt.figure(
                    figsize=(config["fig_info"]["fig_size"][0], config["fig_info"]["fig_size"][1]))
                sns.kdeplot(
                    data=month_1, x=col, common_norm=True,  fill=True, label=month_1["date"].unique()[0])
                sns.kdeplot(
                    data=month_2, x=col, common_norm=True, fill=True, label=month_2["date"].unique()[0])
                sns.kdeplot(
                    data=month_3, x=col, common_norm=True, fill=True, label=month_3["date"].unique()[0])
                #  color="#69d"
                # children = plt.gca().get_children()
                plt.axvline(config["optimum"][col], ls="--", color="r",
                            label="optimum:"+str(config["optimum"][col]))
                #                 )
                # plt.legend([children[0], l], month_label +
                #            ["optimum:"+str(config["optimum"][col])])
                # plt.legend(loc="best", fontsize=12, labels=(
                #     list(ps_df_for_plot["date"].unique())+["optimum:"+str(config["optimum"][col])]))

                # plt.legend(loc="best", fontsize=12, labels=(
                #     month_label+["optimum:"+str(config["optimum"][col])]))

                # label="optimum:"+str(config["optimum"][col])
                plt.legend(loc="best")
                plt.title(
                    f"Distribution plot of {col}", fontsize=14, weight="bold")
                # plt.savefig(os.path.join(
                #     export_path, f"Distribution of {col}.jpeg"))
                plt.show()


def rej_df_barplot(rej_df, gen_config, show):
    """
    Fucntions to get the dataframe for plotting the monthwise rejection %

    Parameters
    ----------
    :param rej_df_for_barplot: rejection dataframe for plotting barplot
    :type rej_df_for_barplot: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    ----------
    :return: barplot of sand rejection (%) and total rejection (%), dataframe containg the values for plotting the rejections barplots
    :rtype: barplot,pandas.DataFrame
    """
    if not isinstance(rej_df, pd.DataFrame):
        raise TypeError("rej_df_for_barplot must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    # converting into weight
    rej_df["rejection_quantity"] = rej_df["rejection_quantity"] * \
        rej_df["nett_casting_wt"]
    rej_df["total_quantity_produced"] = rej_df["total_quantity_produced"] * \
        rej_df["nett_casting_wt"]
    rej_df = rej_df[((rej_df["date"] > gen_config["periods"]["monthwise"]["start_date"]) & (
        rej_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    # rej_df.fillna(0,inplace=True)
    rej_df.drop(columns=["shift", "heat_no", "component_id", "no_of_boxes_poured",
                "no_of_castings_per_box"], inplace=True)
    cols_to_add = list(set(
        rej_df.columns)-{"date", "total_quantity_produced", "rejection_quantity", "nett_casting_wt"})
    rej_df["total_rejection_quantity"] = rej_df[cols_to_add].sum(axis=1)
    # converting into weight
    rej_df["total_rejection_quantity"] = rej_df["total_rejection_quantity"] * \
        rej_df["nett_casting_wt"]

    rej_df.drop(cols_to_add+["nett_casting_wt"], inplace=True, axis=1)

    rej_df["date"] = pd.to_datetime(rej_df["date"])
    rej_df['date'] = rej_df['date'].dt.strftime('%b-%y')
    rej_df = rej_df.groupby("date", as_index=False, sort=False).sum()
    abc = rej_df.copy(deep=True)
    rej_df["Sand rejection (%)"] = round(rej_df["rejection_quantity"] /
                                         rej_df["total_quantity_produced"]*100, 2)
    rej_df["Total rejection (%)"] = round(rej_df["total_rejection_quantity"] /
                                          rej_df["total_quantity_produced"]*100, 2)
    rej_df.drop(columns=["total_quantity_produced",
                "rejection_quantity", "total_rejection_quantity"], inplace=True)
    if show:
        fig, axes = plt.subplots(1, 2, figsize=(14, 6))
        fig.suptitle("Monthwise rejection(%)", fontsize=14, weight="bold")
        xticks = list(rej_df["date"].unique())
        axes[0].bar(rej_df["date"], rej_df["Sand rejection (%)"],
                    width=0.4, color="darkolivegreen")
        axes[0].axhline(gen_config["baseline_rej"]["Sand rejection (%)"], ls='--', color='red',
                        label="Baseline:"+str(gen_config["baseline_rej"]["Sand rejection (%)"]))
        axes[0].bar_label((axes[0].containers[0]))
        axes[0].set_ylabel("Sand rejection (%)", fontsize=12)
        axes[0].set_xlabel("")
        axes[0].set_xticklabels(rotation=45, fontsize=12, labels=xticks)
        axes[0].legend(prop={"size": 10}, fontsize=12)
        axes[0].set_title("Monthwise Sand rejection (%)",
                          fontsize=14, weight="bold")
        axes[0].set_ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
        axes[1].bar(rej_df["date"], rej_df["Total rejection (%)"],
                    width=0.4, color="#23395d")
        axes[1].axhline(gen_config["baseline_rej"]["Total rejection (%)"], ls='--', color='r',
                        label="Baseline:"+str(gen_config["baseline_rej"]["Total rejection (%)"]))
        axes[1].bar_label((axes[1].containers[0]))
        axes[1].set_ylabel("Total rejection (%)", fontsize=12)
        axes[1].set_xlabel("")
        axes[1].set_xticklabels(rotation=45, fontsize=12, labels=xticks)
        axes[1].set_title("Monthwise Total rejection (%)",
                          fontsize=14, weight="bold")
        axes[1].legend(prop={"size": 10}, fontsize=12)
        axes[1].set_ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
        
        # plt.close()
    return rej_df, abc, cols_to_add


def cons_df_for_boxplot(cons_df, gen_config, show):
    """
    Function to return cosumption data frame for plotting the boxplot

    Parameters
    ----------
    :param cons_df: consumption data frame
    :type cons_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    ----------
    :return : boxplot of additives, dataframe containing the additive values for plotting the boxplot
    :rtype : boxplot,pandas.DataFrame
    """
    if not isinstance(cons_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")
   
    # some of the batches are zero or negative so removing those rows
    cons_df = cons_df[gen_config["consumption_columns"]]
    cons_df["component_id"] = cons_df["component_id"].apply(str)
    cons_df = cons_df[cons_df["no_of_batches"] > 0]
    req_columns = ["bentonite", "freshsilicasand", "lca"]

    for col in req_columns:
        cons_df[col + " "+"(kg/batch)"] = round((cons_df[col] /
                                                 cons_df["return_sand"]*gen_config["recycle_sand_capacity"]), 2)
    final_cols = [cols+" "+"(kg/batch)" for cols in req_columns]
    # cons_comp_df=cons_comp_df[cons_comp_df["Core sand (kg/batch)"]<=cons_comp_df["Core sand (kg/batch)"].quantile(0.999)]
    cons_df = cons_df[["date", "shift"]+final_cols]

    final_data = cons_df[((cons_df["date"] >= gen_config["periods"]["monthwise"]["start_date"]) & (
        cons_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    final_data["date"] = final_data["date"].dt.strftime("%b-%y")
    if show:
        for col in final_data.columns:
            if col not in ["date", "shift"]:
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                ax = sns.boxplot(
                    x="date", y=col, data=final_data, palette="Blues_r")
                # plt.axhline(gen_config["baseline_addition"][col],label="Baseline-"+str(gen_config["baseline_addition"][col]),ls='--',color="red")
                ax.set_xlabel("")
                ax.set_ylabel(col, fontsize=12)
                ax.set_xticklabels(fontsize=12, labels=list(
                    final_data["date"].unique()), rotation=30)
                plt.title("Variability in additon of " +
                          col, fontsize=14, weight="bold")
                
                plt.show()
                for month in list(final_data["date"].unique()):
                    print(f"{color.BOLD} {month},{col},median:{final_data[final_data['date']==month][col].median()} {color.END}")
    return final_data


def grouped_barchart(rej_df, gen_config, show):
    """"
    Functions to plot the mean chart of the top two deviated paramertes.

    Parameters
    ----------
    :param rej_df: consumption dataframe for plotting grouped_barchart
    :type rej_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: paramerter whether to show plot or not
    :type show: bool

    Returns
    ----------
    :return: grouped bar chart,dataframe containing values to plot grouped barchart
    :rtype: bar chart, pandas.DataFrame
"""
    if not isinstance(rej_df, pd.DataFrame):
        raise TypeError("rej_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")
   

    rej_df["component_id"] = rej_df["component_id"].apply(str)
    # rej_df["total_sand_rejection_quantity_weight"] = rej_df["rejection_quantity"] * \
    #     rej_df["nett_casting_wt"]
    rej_df["total_quantity_weight"] = rej_df["total_quantity_produced"] * \
        rej_df["nett_casting_wt"]
    group_dict = {}
    for comp in list(rej_df["component_id"]):
        for grp in list(gen_config["group"].keys()):
            if comp in gen_config["group"][grp]:
                group_dict[comp] = grp
    rej_df["Group"] = rej_df["component_id"].apply(lambda x: group_dict[x])
    months_to_analyse_df = rej_df[((rej_df["date"] >= gen_config["periods"]["monthwise"]["start_date"]) & (
        rej_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    months_to_analyse_df["date"] = months_to_analyse_df["date"].dt.strftime(
        "%b-%y")
    month_df_agg = months_to_analyse_df.groupby(
        ["date", "Group"], as_index=False, sort=False).sum()
    month_df_agg["Production"] = month_df_agg["total_quantity_weight"]/1000
    final_df = month_df_agg[["date", "Group", "Production"]]

    group_list = list(gen_config["group"].keys())
    temp_df = pd.DataFrame(columns=["date"]+group_list)
    temp_df["date"] = list(final_df["date"].unique())
    for col in group_list:

        unique_groups = final_df["Group"].unique()
        unique_dates = final_df["date"].unique()
        for date_ in unique_dates:
            for group_ in unique_groups:
                if final_df[(final_df["date"]==date_) & (final_df["Group"]==group_)].empty:
                    final_df = final_df.append(pd.Series({"date": date_, "Group": group_, "Production": 0}), ignore_index=True)
        
        temp_df[col] = final_df[final_df["Group"]
                            == col]["Production"].values


    if show:
        fig = plt.figure(figsize=(
            gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
        ax = sns.barplot(x="date", y="Production",
                         hue="Group", data=final_df, palette="Greens_r")
        xticks = list(final_df["date"].unique())
        for container in ax.containers:
            ax.bar_label(container)
        plt.title("Production (MT) in different groups")
        ax.set_ylabel("Production (MT)", fontsize=12)
        ax.set_xlabel("")
        ax.set_xticklabels(rotation=30, fontsize=12, labels=xticks)
        # plt.legend(prop={"size":10},bbox_to_anchor=(0.6,-0.22),ncol=len(list(gen_config["group"].keys())),fontsize=gen_config["fig_info"]["fontsize"])
        plt.legend()
        plt.title("Monthwise"+" "+"Production (MT)",
                  fontsize=14, weight="bold")
        # plt.savefig(os.path.join(
        #     export_path, "Grouped bar chart.jpeg"), dpi=300)
        # plt.show()
        plt.close()

    return temp_df


def core_sand_boxplot(cons_df,component_df, gen_config, show):
    """
    Function to plot the boxplot of additives and core influx

    Parameters
    ----------
    :param cons_df: consumption dataframe for plotting the boxplot of core sand (MT/Shift).
    :type cons_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    -----------
    :return: boxplot of different additves and core influx, dataframe containing the values for plotting the boxplot
    :rtype: boxplot, pandas.DataFrame
    """
    if not isinstance(cons_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")
  
    component_df = component_df[gen_config["component_columns"]]
    component_df["component_id"] = component_df["component_id"].apply(str)
    merged_df = pd.merge(cons_df, component_df, on="component_id",how="left")
    merged_df["core_sand"]=merged_df["core_sand"]*merged_df["cavities"]
    cons_df = merged_df.groupby(["date", "shift"], as_index=False).sum()
    cons_df.rename(columns={"core_sand": "core_sand (MT/Shift)"}, inplace=True)
    final_data = cons_df[((cons_df["date"] >= gen_config["periods"]["monthwise"]["start_date"]) & (
        cons_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    final_data["date"] = final_data["date"].dt.strftime("%b-%y")


    if show:
        for col in final_data.columns:
            if col == "core_sand (MT/Shift)":
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                ax = sns.boxplot(
                    x="date", y=col, data=final_data, palette="Blues_r")
                # plt.axhline(gen_config["baseline_addition"][col],label="Baseline-"+str(gen_config["baseline_addition"][col]),ls='--',color="red",linewidth=1.5)
                ax.set_xlabel("")
                ax.set_ylabel(col, fontsize=12)
                ax.set_xticklabels(fontsize=12, labels=list(
                    final_data["date"].unique()), rotation=30)
                plt.title("Variability of " + col, fontsize=14, weight="bold")
                # if "/" in col:
                #     col = col.replace("/", "_")
                # plt.savefig(os.path.join(
                #     export_path, f"Distribution of {col}.jpeg"), dpi=300)
                plt.show()
                for month in list(final_data["date"].unique()):
                    print(f"{color.BOLD} {month},{col},median:{final_data[final_data['date']==month][col].median()} {color.END}")
    return final_data


def sand_fusion_boxplot(df, gen_config, results_dir, show):
    """
    Function to give the boxplot distribution of sandfusion weightage

    Parameters
    -----------
    :param df:sandfusion dataframe
    :type df:pandas.DataFrame
    :param gen_config: General configuration file
    :param results_dir: Path to save the results
    :type results_dir: string
    :param show:Used to show the plot
    :type show: bool

    Config (optional, defaults keep the old behaviour)
    -----------
    "sand_fusion": {"column": "sand_fusion_weightage", "baseline": 7.5}

    Returns
    :return : Boxplot of the distribution of sandfusion weightage and dataframe used for plotting the boxpot of the sandfuison weightage
    :rtype : boxplot,pandas.DataFrame
    """
    sf_config = gen_config.get("sand_fusion", {})
    col = sf_config.get("column", "sand_fusion_weightage")
    baseline = sf_config.get("baseline", 7.5)

    df["date"] = pd.to_datetime(df["date"])
    df = df[((df["date"] >= gen_config["periods"]["monthwise"]["start_date"]) & (
        (df["date"] <= gen_config["periods"]["monthwise"]["end_date"])))]
    df["date"] = df["date"].dt.strftime("%b-%y")
    req_cols = ["date", col]
    df = df[req_cols]
    df.index = range(len(df))

    if show:
        fig = plt.figure(figsize=(
            gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
        ax = sns.boxplot(x="date", y=col, data=df)
        plt.axhline(baseline, label="Baseline-"+str(baseline),
                    ls='--', color="red", linewidth=1.5)
        ax.set_xlabel("")
        ax.set_ylabel(col,
                      fontsize=gen_config["fig_info"]["fontsize"])
        ax.set_xticklabels(fontsize=gen_config["fig_info"]["fontsize"], labels=list(
            df["date"].unique()), rotation=45)
        plt.legend(loc="best", fontsize=gen_config["fig_info"]["fontsize"])
        plt.title("Variability in "+col,
                  fontsize=14, weight="bold")
        plt.savefig(os.path.join(
            results_dir, "Variability in Sandfusion.jpeg"), bbox_inches="tight")
        # plt.show()
    return df


def stacked_production_barchart(final_df, gen_config, results_dir, show):
    """
    Function to plot the monthwise production (MT) as stacked bars, one segment per group
    (used instead of the grouped bar chart, e.g. for GPI)

    Parameters
    -----------
    :param final_df: dataframe returned by grouped_barchart_updated (columns: date, Group, Production)
    :type final_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param results_dir: Path to save the results
    :type results_dir: string
    :param show: Used to show the plot
    :type show: bool

    Config (optional)
    -----------
    "production_palette": "Greens_r"   (default)

    Returns
    -----------
    :return: stacked bar chart, dataframe used for plotting (rows = months + Baseline, columns = groups)
    :rtype: bar chart, pandas.DataFrame
    """
    if not isinstance(final_df, pd.DataFrame):
        raise TypeError("final_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    xticks = list(final_df["date"].unique())
    # groups in the order of the config, any extra group at the end
    group_order = [g for g in gen_config["group"].keys()
                   if g in set(final_df["Group"])]
    group_order += [g for g in final_df["Group"].unique()
                    if g not in group_order]
    stacked_df = final_df.pivot_table(index="date", columns="Group",
                                      values="Production", aggfunc="sum",
                                      fill_value=0)
    stacked_df = stacked_df.reindex(index=xticks, columns=group_order,
                                    fill_value=0)

    if show:
        fig, ax = plt.subplots(figsize=(
            gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
        colors = list(sns.color_palette(
            gen_config.get("production_palette", "Greens_r"), len(group_order)))
        stacked_df.plot(kind="bar", stacked=True, ax=ax, color=colors,
                        edgecolor="white", linewidth=2, width=0.78)
        # value inside each segment (blank for empty), black/white text by fill colour
        for container, fill in zip(ax.containers, colors):
            ink = "white" if (0.299*fill[0] + 0.587*fill[1] + 0.114*fill[2]) < 0.5 else "black"
            ax.bar_label(container, label_type="center", fontsize=8, color=ink,
                         labels=[f"{v.get_height():.0f}" if v.get_height() > 0
                                 else "" for v in container])
        # total on top of every bar
        ax.bar_label(ax.containers[-1],
                     labels=[f"{t:.0f}" for t in stacked_df.sum(axis=1)],
                     padding=3, fontsize=9, weight="bold")
        ax.set_ylabel("Production (MT)", fontsize=12)
        ax.set_xlabel("")
        ax.set_xticklabels(xticks, rotation=45, fontsize=12)
        ax.set_ylim(0, stacked_df.sum(axis=1).max()*1.15)
        plt.legend(title="Group", loc="upper center", bbox_to_anchor=(0.5, -0.2),
                   ncol=4, fontsize=11, title_fontsize=12, frameon=False)
        plt.title("Monthwise"+" "+"Production (MT)",
                  fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
        plt.savefig(os.path.join(
            results_dir, "Grouped bar chart.jpeg"), bbox_inches="tight")
        # plt.show()

    return stacked_df


def stacked_barchart(df, config):
    df.set_index("date", inplace=True)
    df_prop = df.div(df.sum(axis=1), axis=0)*100

    df_prop.plot(kind='bar',
                 stacked=True,
                 colormap='tab20c',
                 figsize=(config["fig_info"]["fig_size"][0], config["fig_info"]["fig_size"][1]))

    plt.title("Production (MT) in different groups",
              weight="bold", fontsize=config["fig_info"]["fontsize"])
    plt.legend(bbox_to_anchor=(0.65, -0.15), ncol=len(df.columns))
    plt.ylabel("Percentages")
    plt.xticks(rotation=45)
    plt.xlabel("")

    for n, x in enumerate([*df.index.values]):
        for (proportion, count, y_loc) in zip(df_prop.loc[x],
                                              df.loc[x],
                                              df_prop.loc[x].cumsum()):

            plt.text(x=n - 0.2,
                     y=(y_loc - proportion) + (proportion / 2)-1,
                     s=f'{np.round(count,1)}(MT)\n({np.round(proportion, 1)}%)',
                     color="black",
                     fontsize=10,
                     fontweight="bold")

    plt.show()


def stacked_barchart_updated(df, config):
    df.set_index("date", inplace=True)
    ax = df.plot(kind='bar', stacked=True, figsize=(config["fig_info"]["fig_size"][0], config["fig_info"]["fig_size"][1]),
                 rot=45, colormap="tab20c")
    plt.title("Production (MT) in different groups",
              fontsize=config["fig_info"]["fontsize"], weight="bold")
    plt.legend(bbox_to_anchor=(1, 1), ncol=1,
               fontsize=config["fig_info"]["fontsize"])
    plt.ylabel("Production (MT)", fontsize=config["fig_info"]["fontsize"])
    plt.xticks(rotation=45, fontsize=config["fig_info"]["fontsize"])
    plt.xlabel("")
    for c in ax.containers:
        # Optional: if the segment is small or 0, customize the labels
        labels = [str(np.round(v.get_height(), 2))
                  if v.get_height() > 0 else '' for v in c]

        # remove the labels parameter if it's not needed for customized labels
        ax.bar_label(c, labels=labels, label_type='center',
                     weight='bold', fontsize=10)

    plt.show()


def rej_df_barplot_updated(gen_config):
    """
    Fucntions to get the dataframe for plotting the monthwise rejection%

    Parameters
    ----------
    :param rej_df_for_barplot: rejection dataframe for plotting barplot
    :type rej_df_for_barplot: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    ----------
    :return: barplot of sand rejection (%) and total rejection (%), dataframe containg the values for plotting the rejections barplots
    :rtype: barplot,pandas.DataFrame
    """
    rej_df = pd.DataFrame.from_dict(gen_config["hardcoded_rej"])
    fig, axes = plt.subplots(1, 2, figsize=(
        gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
    fig.suptitle("Monthwise rejection(%)",
                 fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
    xticks = list(rej_df["date"].unique())
    # ax=sns.barplot(x="date",y=col,data=rej_df,alpha=0.5,linewidth=2,palette="Set2")
    sns.barplot(ax=axes[0], x="date", y="Sand rejection (%)",
                data=rej_df, alpha=0.5, linewidth=2, palette="Blues_r")
    # plt.axhline(gen_config["baseline_rej"][col], ls='--',color='red',label="Baseline:"+str(gen_config["baseline_rej"][col]))
    axes[0].axhline(gen_config["baseline_rej"]["Sand rejection (%)"], ls='--', color='red',
                    label="Baseline:"+str(gen_config["baseline_rej"]["Sand rejection (%)"]))
    axes[0].bar_label((axes[0].containers[0]))
    axes[0].set_ylabel("Sand rejection (%)", fontsize=12)
    axes[0].set_xlabel("")
    axes[0].set_xticklabels(rotation=45, fontsize=12, labels=xticks)
    axes[0].legend(prop={"size": 10}, fontsize=12)
    axes[0].set_title("Monthwise Sand rejection (%)",
                      fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
    axes[0].set_ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
    sns.barplot(ax=axes[1], x="date", y="Total rejection (%)",
                data=rej_df, alpha=0.5, linewidth=2, palette="Greens_r")
    plt.ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
    # plt.axhline(gen_config["baseline_rej"][col], ls='--',color='red',label="Baseline:"+str(gen_config["baseline_rej"][col]))
    axes[1].axhline(gen_config["baseline_rej"]["Total rejection (%)"], ls='--', color='red',
                    label="Baseline:"+str(gen_config["baseline_rej"]["Total rejection (%)"]))
    axes[1].bar_label((axes[1].containers[0]))
    axes[1].set_ylabel("Total rejection (%)", fontsize=12)
    axes[1].set_xlabel("")
    axes[1].set_xticklabels(rotation=45, fontsize=12, labels=xticks)
    axes[1].set_title("Monthwise Total rejection (%)",
                      fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
    axes[1].legend(prop={"size": 10}, fontsize=12)
    axes[1].set_ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))

    plt.ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
    # plt.savefig(os.path.join(results_dir, f"Rejection barplot of {col}"),bbox_inches="tight")
    # plt.savefig(os.path.join(results_dir, f"Rejection barplot"),
    #             bbox_inches="tight")
    plt.show()
    return rej_df
