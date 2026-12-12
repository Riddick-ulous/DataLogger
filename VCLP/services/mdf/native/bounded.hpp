#pragma once

// Pinned private mdflib access is confined to this host shadow adapter.
// Caller owns the current block until this synchronous storage call returns.
#include "mdf4writer.h"
#include "cg4block.h"
#include "dg4block.h"
#include "dt4block.h"
#include "mdf/mdffile.h"
#include "mdf/iheader.h"

#include <cstddef>
#include <memory>
#include <span>
#include <unistd.h>

namespace vclp::recording {

class BoundedMdf : public mdf::detail::Mdf4Writer {
public:
    bool open(mdf::IChannelGroup* group, std::size_t block_limit, std::size_t expected_width = 0, unsigned record_id_width = 0) {
        auto* dg = GetLastDg4();
        group_ = dynamic_cast<mdf::detail::Cg4Block*>(group);
        if (!group_ || !dg || (record_id_width == 0 && dg->Cg4().size() != 1) ||
            record_id_width > 1 || dg->RecordIdSize() != record_id_width ||
            CompressData() || !block_limit || !PrepareForWriting())
            return false;
        width_ = group_->NofDataBytes() + record_id_width;
        limit_ = block_limit;
        record_id_ = record_id_width ? group_->RecordId() : 0;
        if ((record_id_width && (!record_id_ || record_id_ > 255)) || group_->NofInvalidBytes() || !width_ || width_ > limit_ || (expected_width && expected_width != width_)) return false;
        file_.reset(std::fopen(filename_.c_str(), "wbx"));
        if (!file_ || !mdf_file_->Write(file_.get())) return false;
        SetDataPosition(file_.get());
        if (dg->DataBlockList().empty()) return false;
        dt_ = dynamic_cast<mdf::detail::Dt4Block*>(dg->DataBlockList().back().get());
        return dt_ && dt_->DataPosition() > 0 && !std::ferror(file_.get()) &&
               ::fseeko(file_.get(), dt_->DataPosition(), SEEK_SET) == 0;
    }

    bool append(std::span<const std::byte> bytes) {
        if (failed_ || !file_ || bytes.empty() || bytes.size() > limit_ ||
            bytes.size() % width_ || bytes.size() > SIZE_MAX - 24 - data_bytes_)
            return false;
        if (record_id_)
            for (std::size_t offset = 0; offset < bytes.size(); offset += width_)
                if (std::to_integer<unsigned>(bytes[offset]) != record_id_) return false;
        if (std::fwrite(bytes.data(), 1, bytes.size(), file_.get()) != bytes.size()) {
            failed_ = true;
            return false;
        }
        data_bytes_ += bytes.size();
        return true;
    }

    bool finish() {
        if (failed_ || !file_ || std::fflush(file_.get())) return false;
        dt_->UpdateBlockSize(file_.get(), 24 + data_bytes_);
        group_->NofSamples(data_bytes_ / width_);
        bool ok = mdf_file_->Write(file_.get()) && !std::fflush(file_.get()) &&
                  !std::ferror(file_.get()) && !::fsync(::fileno(file_.get()));
        return std::fclose(file_.release()) == 0 && ok;
    }

private:
    struct Close { void operator()(std::FILE* file) const { std::fclose(file); } };
    std::unique_ptr<std::FILE, Close> file_;
    mdf::detail::Cg4Block* group_ = nullptr;
    mdf::detail::Dt4Block* dt_ = nullptr;
    std::size_t width_ = 0, limit_ = 0, data_bytes_ = 0;
    unsigned record_id_ = 0;
    bool failed_ = false;
};
}
