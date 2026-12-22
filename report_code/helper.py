# -*- coding: UTF-8 -*-
import os
import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd
from matplotlib.ticker import PercentFormatter


def pareto_chart_updated(df, component_df_, gen_config, results_dir, show):
    """
    Fucntions to plot the pareto chart of the produced component for the current week

    Parameters
    ----------
    :param df: consumption dataframe for plotting the pareto chart of the produced component
    :type df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    ----------
    :return: pareto chart of the produced component for the current week,dataframe containing the values to plot pareto chart
    :rtype: pareto chart, pandas.DataFrame
    """

    if not isinstance(df, pd.DataFrame):
        raise TypeError("cons_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    df["component_id"] = df["component_id"].apply(str)

    component_df_ = component_df_[gen_config["component_columns"]]
    component_df_["component_id"] = component_df_["component_id"].apply(str)
    merged_df = pd.merge(df, component_df_, on="component_id")
    merged_df["Production"] = round((
        merged_df["no_of_moulds"]*merged_df["cavities"]*merged_df["weight_of_component"])/1000, 2)
    merged_df = merged_df[merged_df["no_of_batches"] > 0]
    merged_df = merged_df[((merged_df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (

        merged_df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    numeric_cols = merged_df.select_dtypes(include='number').columns
  
    group_cols = ['component_id'] + list(numeric_cols)

    # Keep only numeric columns and group key
    merged_numeric = merged_df[group_cols]

    # Group and sum
    merged_df = merged_numeric.groupby("component_id", as_index=False).sum()
    merged_df = merged_df.sort_values("Production", ascending=False)
    merged_df = merged_df[["component_id", "Production"]]
    merged_df.set_index("component_id", inplace=True)
    merged_df["Production(%)"] = round(
        (merged_df["Production"]/merged_df["Production"].sum())*100, 1)
    merged_df["Cumulative production (%)"] = merged_df["Production(%)"].cumsum(
    )
    merged_df = merged_df[["Production(%)", "Cumulative production (%)"]]
    if show == True:
        # create basic bar plot
        fig, ax = plt.subplots(figsize=(
            gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
        ax.bar(merged_df.index, merged_df['Production(%)'],
               color="#548134", label="Production (%)")
        ax.bar_label((ax.containers[0]), size=8)
        plt.ylabel("Production (%)", fontsize=12)
        # add cumulative percentage line to plot
        ax2 = ax.twinx()
        ax2.plot(merged_df.index, merged_df['Cumulative production (%)'],
                 color="#104E8B", marker="D")
        ax2.yaxis.set_major_formatter(PercentFormatter())

        # specify axis colors
        ax.tick_params(axis='y')
        ax2.tick_params(axis='y', colors="#104E8B")
        ax2.axhline(80, color="red", ls="--", label="80%")
        plt.ylabel("Cumulative production (%)", color="#104E8B", fontsize=12)
        plt.ylim(0,)
        for tick in ax.get_xticklabels():
            tick.set_rotation(90)
            tick.set_color(color="black")
        plt.title("Product mix - Pareto plot",
                  fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
        plt.legend(loc="center right", fontsize=12)
        plt.savefig(os.path.join(results_dir, "Pareto chart"),
                    bbox_inches="tight")
        # plt.show()
    return merged_df


def rej_df_barplot(rej_df, gen_config, results_dir, show):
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
    if not isinstance(rej_df, pd.DataFrame):
        raise TypeError("rej_df_for_barplot must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")
    rej_df["rejection_quantity"] = rej_df["rejection_quantity"] * \
        rej_df["nett_casting_wt"]
    rej_df["total_quantity_produced"] = rej_df["total_quantity_produced"] * \
        rej_df["nett_casting_wt"]
    rej_df = rej_df[((rej_df["date"] > gen_config["periods"]["monthwise"]["start_date"]) & (
        rej_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    rej_df.drop(columns=["shift", "heat_no", "component_id",
                "no_of_boxes_poured", "no_of_castings_per_box"], inplace=True)
    cols_to_add = list(set(
        rej_df.columns)-{"date", "total_quantity_produced", "rejection_quantity", "nett_casting_wt"})
    rej_df["total_rejection_quantity"] = rej_df[cols_to_add].sum(axis=1)
    rej_df["total_rejection_quantity"] = rej_df["total_rejection_quantity"] * \
        rej_df["nett_casting_wt"]
    rej_df.drop(cols_to_add+["nett_casting_wt"], inplace=True, axis=1)
    rej_df["date"] = pd.to_datetime(rej_df["date"])
    rej_df['date'] = rej_df['date'].dt.strftime('%b-%y')
    rej_df = rej_df.groupby("date", as_index=False, sort=False).sum()
    rej_df["Sand rejection (%)"] = round(
        (rej_df["rejection_quantity"]/rej_df["total_quantity_produced"]*100), 2)
    rej_df["Total rejection (%)"] = round(
        (rej_df["total_rejection_quantity"]/rej_df["total_quantity_produced"]*100), 2)
    rej_df.drop(columns=["total_quantity_produced",
                "rejection_quantity", "total_rejection_quantity"], inplace=True)
    if show == True:
        # for col in rej_df.columns:
        #     if col !="date":
        # fig=plt.figure(figsize=(gen_config["fig_info"]["fig_size"][0],gen_config["fig_info"]["fig_size"][1]))
        fig, axes = plt.subplots(1, 2, figsize=(
            gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
        fig.suptitle("Monthwise rejection(%)",
                     fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
        xticks = list(rej_df["date"].unique())
        # ax=sns.barplot(x="date",y=col,data=rej_df,alpha=0.5,linewidth=2,palette="Set2")
        sns.barplot(ax=axes[0], x="date", y="Sand rejection (%)",
                    data=rej_df, alpha=0.5, linewidth=2,color="#03a9fc",edgecolor='Black')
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
                    data=rej_df, alpha=0.5, linewidth=2, color="Green",edgecolor='Black')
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
        # plt.legend(prop={"size":10},fontsize=12)
        # plt.title("Monthwise"+" "+col,fontsize=gen_config["fig_info"]["fontsize"],weight="bold")
        plt.ylim(0, round((rej_df["Total rejection (%)"].max()+1), 0))
        # plt.savefig(os.path.join(results_dir, f"Rejection barplot of {col}"),bbox_inches="tight")
        plt.savefig(os.path.join(
            results_dir, f"Rejection barplot.jpeg"), bbox_inches="tight")
        # plt.show()
    return rej_df


def cons_df_for_boxplot(cons_df, gen_config, results_dir, show):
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
    basline_data = cons_df[((cons_df["date"] >= gen_config["periods"]["baseline"]["start_date"]) & (
        cons_df["date"] <= gen_config["periods"]["baseline"]["end_date"]))]
    basline_data["date"] = basline_data["date"].apply(lambda row: "Baseline")

    previous_week = cons_df[((cons_df["date"] >= gen_config["periods"]["previous_week"]["start_date"]) & (
        cons_df["date"] <= gen_config["periods"]["previous_week"]["end_date"]))]
    previous_week["date"] = previous_week["date"].apply(
        lambda row: "Previous_week")

    current_week = cons_df[((cons_df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (
        cons_df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    current_week["date"] = current_week["date"].apply(
        lambda row: "Current_week")
    final_data = pd.concat([basline_data, previous_week, current_week], axis=0)
    final_data.index = range(len(final_data))

    if show == True:
        for col in final_data.columns:
            if col not in ["date", "shift"]:
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                 # print additive median addition
                print(f"{col}: {final_data[final_data['date'] == 'Baseline'][col].median()}")
                ax = sns.boxplot(
                    x="date", y=col, data=final_data, palette="Blues_r")
                plt.axhline(gen_config["baseline_addition"][col], label="Baseline-"+str(
                    gen_config["baseline_addition"][col]), ls='--', color="red")
                ax.set_xlabel("")
                ax.set_ylabel(col, fontsize=12)
                ax.set_xticklabels(fontsize=12, labels=[
                                   "Baseline", "Previous week", "Current week"], rotation=1)
                # fig.set_ylabel("Density",fontsize=15)
                plt.legend(loc="best", fontsize=12)
                plt.title("Variability in additon of " + col,
                          fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
                if "\\" in col:
                    col = col.replace("\\", "_")
                if "/" in col:
                    col = col.replace("/", "_")

                plt.savefig(os.path.join(
                    results_dir, f"Consumption boxplot of {col}.jpeg"), bbox_inches="tight")
                # plt.show()
    return final_data


def ps_df_analysis(ps_df, gen_config):
    """
    Functions to return the preared sand data for density plot and mean chart.

    Parameters
    -------------
    :param ps_df: Prepared sand data frame
    :type ps_df: pandas.DataFrame
    :param gen_config: General configuration file

    Returns 
    ------------
    :return : returns preared sand data frame for density plot and mean chart.
    :rtype : pandas.DataFrame
    """
    if not isinstance(ps_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")

    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")

    ps_df = ps_df.fillna(method="ffill").fillna(method="bfill")
    ps_df = ps_df[ps_df["component_id"].astype(str).isin(
        gen_config["group"][gen_config["Group_for_analysis"]])]
    req_cols = ["date"]+list(gen_config["optimum"].keys())
    ps_df = ps_df[req_cols]

    return ps_df


def density_plot(ps_df, gen_config, results_dir, show):
    """
    Fucntion to plot the distribution plot of top two deviated paramertes from the optimum

    Paramertes
    -------------
    :param ps_df: prepared sand dataframe to plot the distribution plot
    :type ps_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: bool value to show the plot or not
    :type show: bool

    Returns 
    ----------
    :returns: distribution plot of top two deviated paramertes from the optimum, dataframe of top two deviated paramertes,list of top two deviated paramertes
    :rtype: distribution plot, pandas.DataFrame, List

    """
    if not isinstance(ps_df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")

    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dict")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    previous_week = ps_df[((ps_df["date"] >= gen_config["periods"]["previous_week"]["start_date"]) & (
        ps_df["date"] <= gen_config["periods"]["previous_week"]["end_date"]))]
    previous_week["date"] = "Previous_week"

    current_week = ps_df[((ps_df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (
        ps_df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    current_week["date"] = "Current_week"
    deviation_dict = {}
    for col in current_week.columns:
        if col != "date":
            dev = abs(round((current_week[col].median(
            )-gen_config["optimum"][col])/(gen_config["optimum"][col])*100, 2))
            deviation_dict[col] = dev
    deviation_df = pd.DataFrame(deviation_dict.items(), columns=[
                                "Properties", "deviation%"])
    deviation_df = deviation_df.sort_values("deviation%", ascending=False)
    deviation_df.index = range(len(deviation_df))
    req_properties = [deviation_df.iloc[0, 0], deviation_df.iloc[1, 0]]
    previous_week = previous_week[["date"]+req_properties]
    previous_week.index = range(len(previous_week))
    current_week = current_week[["date"]+req_properties]
    current_week.index = range(len(current_week))
    if show == True:
        for col in previous_week.columns:
            if col != "date":
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                fig = sns.kdeplot(
                    previous_week[col], shade=True, color="#69d", label="previous week")
                fig = sns.kdeplot(
                    current_week[col], shade=True, color="seagreen", label="current week")
                plt.axvline(gen_config["optimum"][col], ls="--", color="r",
                            label="optimum:"+str(gen_config["optimum"][col]))
                fig.set_xlabel(col, fontsize=12)
                fig.set_ylabel("Density", fontsize=12)
                plt.legend(loc="best", fontsize=12)
                plt.title("Distribution plot of " + col+" "+"for previous and current week",
                          fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
                if "\\" in col:
                    col = col.replace("\\", "_")
                if "/" in col:
                    col = col.replace("/", "_")
                plt.savefig(os.path.join(
                    results_dir, f"Density plot of {col}.jpeg"), bbox_inches="tight")
                # plt.show()
    return previous_week, current_week, req_properties, deviation_df


def mean_chart(df, req_prop, gen_config, results_dir, show):
    """"
    Functions to plot the mean chart of the top two deviated paramertes.

    Parameters
    ----------
    :param df: prepared sand data for mean chart.
    :type df: pandas.DataFrame
    :param req_prop: top two deviated paramertes
    :type req_prop: list
    :param gen_config: General configuration file
    :param show: whether to show the plot or not
    :type show: bool

    Returns
    ----------
    :return: mean chart of the top two deviated paramertes,dataframe containing the values of top two deviated paramertes
    :rtype: mean chart , pandas.DataFrame
    """
    if not isinstance(df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")

    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dict")
    if not isinstance(req_prop, list):
        raise TypeError("req_prop must be a list")

    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    df_for_analysis = df[((df["date"] >= gen_config["periods"]["previous_week"]["start_date"]) & (
        df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    current_week = df[((df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (
        df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    current_week["date"] = current_week["date"].apply(
        lambda row: "Current_week")
    df_for_analysis["date"] = pd.to_datetime(df_for_analysis["date"])
    df_for_analysis["date"] = df_for_analysis["date"].dt.strftime('%b-%d')
    df_for_analysis = df_for_analysis.groupby(
        "date", as_index=False, sort=False).mean()
    df_for_analysis = df_for_analysis[["date"]+req_prop]
    df_for_analysis.index = range(len(df_for_analysis))
    if show == True:
        for col in df_for_analysis.columns:
            if col != "date":
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                fig = sns.lineplot(
                    x="date", y=col, data=df_for_analysis, marker="o")
                plt.axhline(df_for_analysis[col].mean(
                ), color="g", ls="--", label="Mean" + " ("+str(round(df_for_analysis[col].mean(), 2))+")")
                plt.axhline(df_for_analysis[col].mean()+df_for_analysis[col].std(), color="r", ls="--", label="1 Sigma" + " (" + str(round(
                    (df_for_analysis[col].mean()-df_for_analysis[col].std()), 2))+" - "+str(round((df_for_analysis[col].mean()+df_for_analysis[col].std()), 2))+")")
                plt.axhline(df_for_analysis[col].mean(
                )-df_for_analysis[col].std(), color="r", ls="--")
                plt.axhline(df_for_analysis[col].mean()+2*df_for_analysis[col].std(), color="b", ls="--", label="2 Sigma" + " (" + str(round(
                    (df_for_analysis[col].mean()-2*df_for_analysis[col].std()), 2))+" - "+str(round((df_for_analysis[col].mean()+2*df_for_analysis[col].std()), 2))+")")
                plt.axhline(df_for_analysis[col].mean(
                )-2*df_for_analysis[col].std(), color="b", ls="--")
                plt.axhline(df_for_analysis[col].mean()+3*df_for_analysis[col].std(), color="k", ls="--", label="LCL-UCL" + " ("+str(round(
                    (df_for_analysis[col].mean()-3*df_for_analysis[col].std()), 2))+" - "+str(round((df_for_analysis[col].mean()+3*df_for_analysis[col].std()), 2))+")")
                plt.axhline(df_for_analysis[col].mean(
                )-3*df_for_analysis[col].std(), color="k", ls="--")
                plt.legend(loc='upper left', bbox_to_anchor=(-0.02, -0.1),
                           fancybox=True, ncol=2, fontsize=gen_config["fig_info"]["fontsize"])
                # plt.legend()
                fig.set_ylabel(col, fontsize=12)
                fig.set_xlabel("")
                fig.set_xticklabels(fontsize=12, labels=list(
                    df_for_analysis["date"]), rotation=1)
                plt.title("Mean chart of " + " " + col,
                          fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
                if "\\" in col:
                    col = col.replace("\\", "_")
                if "/" in col:
                    col = col.replace("/", "_")
                plt.savefig(os.path.join(
                    results_dir, f"Mean chart of {col}.jpeg"), bbox_inches="tight")
                # plt.show()

    return df_for_analysis


def grouped_barchart_updated(cons_df, component_df, gen_config, results_dir, show):
    """"
    Functions to plot the mean chart of the top two deviated paramertes.

    Parameters
    ----------
    :param cons_df: consumption dataframe for plotting grouped_barchart
    :type cons_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: paramerter whether to show plot or not
    :type show: bool

    Returns
    ----------
    :return: grouped bar chart,dataframe containing values to plot grouped barchart
    :rtype: bar chart, pandas.DataFrame
"""
    if not isinstance(cons_df, pd.DataFrame):
        raise TypeError("cons_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")


    component_df = component_df[gen_config["component_columns"]]
    component_df["component_id"] = component_df["component_id"].apply(str)
    cons_df = cons_df[cons_df["no_of_batches"] > 0]
    cons_df["component_id"] = cons_df["component_id"].apply(str)
    group_dict = {}
    for comp in list(cons_df["component_id"]):
        for grp in list(gen_config["group"].keys()):
            if comp in gen_config["group"][grp]:
                group_dict[comp] = grp

    cons_df["Group"] = cons_df["component_id"].apply(lambda x: group_dict[x])
    merged_df = pd.merge(cons_df, component_df, on="component_id",how="left")
    merged_df["Production"] = round((
        merged_df["no_of_moulds"]*merged_df["cavities"]*merged_df["weight_of_component"])/1000, 2)

    months_to_analyse_df = merged_df[((merged_df["date"] >= gen_config["periods"]["monthwise"]["start_date"]) & (
        merged_df["date"] <= gen_config["periods"]["monthwise"]["end_date"]))]
    months_to_analyse_df["date"] = months_to_analyse_df["date"].dt.strftime(
        "%b-%y")
    month_df_agg = months_to_analyse_df.groupby(
        ["date", "Group"], as_index=False, sort=False).sum()
    temp_df = month_df_agg
    temp_df = temp_df[["date", "Group", "Production"]]
    
    baseline_df = merged_df[((merged_df["date"] >= gen_config["periods"]["baseline"]["start_date"]) & (
        merged_df["date"] <= gen_config["periods"]["baseline"]["end_date"]))]
    baseline_df["date"] = baseline_df["date"].dt.strftime("%b-%y")
    numeric_cols = baseline_df.select_dtypes(include='number').columns
    group_cols = ["date", "Group"] + list(numeric_cols)
    baseline_numeric = baseline_df[group_cols]

    baseline_agg = baseline_numeric.groupby(["date", "Group"], as_index=False).sum()
    baseline_agg["date"] = baseline_agg["date"].apply(lambda row: "Baseline")
    baseline_agg = baseline_agg.groupby(
        ["date", "Group"], as_index=False, sort=False).mean()
    baseline_agg = baseline_agg[["date", "Group", "Production"]]
    final_df = pd.DataFrame()
    final_df = pd.concat([final_df, baseline_agg], ignore_index=True)
    final_df = pd.concat([temp_df, baseline_agg], ignore_index=True)
    if show == True:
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
        ax.set_xticklabels(rotation=45, fontsize=12, labels=xticks)
        # plt.legend(prop={"size":10},bbox_to_anchor=(0.6,-0.22),ncol=len(list(gen_config["group"].keys())),fontsize=gen_config["fig_info"]["fontsize"])
        plt.legend()
        plt.title("Monthwise"+" "+"Production (MT)",
                  fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
        plt.savefig(os.path.join(
            results_dir, "Grouped bar chart.jpeg"), bbox_inches="tight")
        # plt.show()

    return final_df, merged_df


def core_sand_boxplot(df, gen_config, results_dir, show):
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
    if not isinstance(df, pd.DataFrame):
        raise TypeError("ps_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    
    df["core_sand"]=df["core_sand"]*df["cavities"]
    df.drop(columns="cavities",inplace=True)
    df = df.groupby(["date", "shift"], as_index=False).sum()
    basline_data = df[((df["date"] >= gen_config["periods"]["baseline"]["start_date"]) & (
        df["date"] <= gen_config["periods"]["baseline"]["end_date"]))]
    basline_data["date"] = basline_data["date"].apply(lambda row: "Bseline")

    previous_week = df[((df["date"] >= gen_config["periods"]["previous_week"]["start_date"]) & (
        df["date"] <= gen_config["periods"]["previous_week"]["end_date"]))]
    previous_week["date"] = previous_week["date"].apply(
        lambda row: "Previous_week")

    current_week = df[((df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (
        df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    current_week["date"] = current_week["date"].apply(
        lambda row: "Current_week")
    final_data = pd.concat([basline_data, previous_week, current_week], axis=0)
    final_data.rename(columns={"core_sand": "core_sand (MT/Shift)"}, inplace=True)
    final_data = final_data[["date", "shift", "core_sand (MT/Shift)"]]
    final_data.index = range(len(final_data))
    if show == True:
        for col in final_data.columns:
            if col == "core_sand (MT/Shift)":
                fig = plt.figure(figsize=(
                    gen_config["fig_info"]["fig_size"][0], gen_config["fig_info"]["fig_size"][1]))
                # print additive median addition
                print(f"{col}: {final_data[final_data['date'] == 'Bseline'][col].median()}")
                ax = sns.boxplot(
                    x="date", y=col, data=final_data, palette="Blues_r")
                plt.axhline(gen_config["baseline_addition"][col], label="Baseline-"+str(
                    gen_config["baseline_addition"][col]), ls='--', color="red", linewidth=1.5)
                ax.set_xlabel("")
                ax.set_ylabel(col, fontsize=12)
                ax.set_xticklabels(fontsize=12, labels=[
                                   "Baseline", "Previous week", "Current week"], rotation=1)
                # fig.set_ylabel("Density",fontsize=15)
                plt.legend(loc="best", fontsize=12)
                plt.title("Variability of " + col,
                          fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
                if "\\" in col:
                    col = col.replace("\\", "_")
                if "/" in col:
                    col = col.replace("/", "_")
                plt.savefig(os.path.join(
                    results_dir, f"Core sand boxsplot of {col}.jpeg"), bbox_inches="tight")
                # plt.show()

    return final_data


def grouped_barchart_week(cons_df, component_df, gen_config, results_dir, show):
    """"
    Functions to plot the mean chart of the top two deviated paramertes.

    Parameters
    ----------
    :param cons_df: consumption dataframe for plotting grouped_barchart
    :type cons_df: pandas.DataFrame
    :param gen_config: General configuration file
    :param show: paramerter whether to show plot or not
    :type show: bool

    Returns
    ----------
    :return: grouped bar chart,dataframe containing values to plot grouped barchart
    :rtype: bar chart, pandas.DataFrame
"""
    if not isinstance(cons_df, pd.DataFrame):
        raise TypeError("cons_df must be a pandas.DataFrame")
    if not isinstance(gen_config, dict):
        raise TypeError("gen_config must be a dictionary")
    if not isinstance(show, bool):
        raise TypeError("show must be a boolean value")

    component_df = component_df[gen_config["component_columns"]]
    component_df["component_id"] = component_df["component_id"].apply(str)
    cons_df = cons_df[cons_df["no_of_batches"] > 0]
    cons_df["component_id"] = cons_df["component_id"].apply(str)
    group_dict = {}
    for comp in list(cons_df["component_id"]):
        for grp in list(gen_config["group"].keys()):
            if comp in gen_config["group"][grp]:
                group_dict[comp] = grp

    cons_df["Group"] = cons_df["component_id"].apply(lambda x: group_dict[x])
    merged_df = pd.merge(cons_df, component_df, on="component_id")
    merged_df["Production"] = round((
        merged_df["no_of_moulds"]*merged_df["cavities"]*merged_df["weight_of_component"])/1000, 2)
    weeks_to_analyse_df = merged_df[((merged_df["date"] >= gen_config["periods"]["current_week"]["start_date"]) & (
        merged_df["date"] <= gen_config["periods"]["current_week"]["end_date"]))]
    weeks_to_analyse_df["date"] = "current week"
    week_df_agg = weeks_to_analyse_df.groupby(
        ["date", "Group"], as_index=False, sort=False).sum()
    final_df = week_df_agg[["date", "Group", "Production"]]

    if show == True:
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
        ax.set_xticklabels(rotation=45, fontsize=12, labels=xticks)
        # plt.legend(prop={"size":10},bbox_to_anchor=(0.6,-0.22),ncol=len(list(gen_config["group"].keys())),fontsize=gen_config["fig_info"]["fontsize"])
        plt.legend()
        plt.title("Current"+" "+"Production (MT)",
                  fontsize=gen_config["fig_info"]["fontsize"], weight="bold")
        plt.savefig(os.path.join(
            results_dir, "Grouped bar chart.jpeg"), bbox_inches="tight")
        # plt.show()

    return final_df
